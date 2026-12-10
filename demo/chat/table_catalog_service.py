"""表目录的账户级装配：索引位置、进程内缓存、后台补齐与上下文渲染。

数据源的实时读取（表名清单、单表字段、批量元数据查询）由调用方以工厂形式注入，本模块不依赖 PyODPS。
索引按数据源存放在账户目录 ``table_catalog/<数据源哈希>/`` 下，只含表名、字段名、类型、注释和进度，不含凭据。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

import table_catalog as tc

LOG = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    raw = str(os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = str(os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


WAIT_SECONDS = _env_float("DEEPANALYZE_TABLE_CATALOG_WAIT_SECONDS", 6.0)  # 分析开始时最多等表名清单多久
# 全新的数据源第一次使用时还没有任何表名：这时多等一会儿，否则这一轮分析一张表都用不上。
FIRST_WAIT_SECONDS = _env_float("DEEPANALYZE_TABLE_CATALOG_FIRST_WAIT_SECONDS", 30.0)
FILL_SECONDS = _env_float("DEEPANALYZE_TABLE_CATALOG_FILL_SECONDS", 1800.0)  # 每次后台补齐的时间预算
NAMES_TTL_SECONDS = _env_float("DEEPANALYZE_TABLE_CATALOG_NAMES_TTL_SECONDS", 86400.0)  # 表名清单多久重新读一次
LIVE_TABLES = _env_int("DEEPANALYZE_TABLE_CATALOG_LIVE_TABLES", 5)  # 候选表里字段未知的，最多现读几张
MAX_CANDIDATES = _env_int("DEEPANALYZE_TABLE_CANDIDATES", 30)

BUILDING_NOTE_ZH = (
    "本数据源的表目录正在后台建立（先取表名，再逐批读字段名），本轮还没有可用的表清单和候选表。"
    "本轮只使用用户在问题或对话里明确点名的表，并用小查询核对它的字段；用户没有点名任何表时，不要猜表名，"
    "也不要查 INFORMATION_SCHEMA、SHOW TABLES、DESCRIBE，或到文件系统里找数据文件——直接说明表目录还在建立、请稍后重试。"
    "目录建好后，后面的分析会自动带上候选表和命中字段。"
)
BUILDING_NOTE_EN = (
    "The table catalog for this data source is being built in the background (table names first, then field names in batches), "
    "so this run has no table list or candidates. Use only tables the user named explicitly in the question or conversation, "
    "checked with a small query. If no table was named, do not guess table names, do not query INFORMATION_SCHEMA, SHOW TABLES or "
    "DESCRIBE, and do not look for data files on the file system: say that the catalog is still being built and ask to retry later. "
    "Later runs will carry candidate tables and matched fields automatically."
)


@dataclass(frozen=True)
class IndexReaders:
    """调用方注入的数据源读取方式；每次调用都应新建连接或复用线程内连接，不在模块级保存客户端。"""

    list_names: Callable[[], Sequence[str]]
    read_structure: Callable[[str], Any]
    batch_read: Optional[Callable[[Sequence[str]], Mapping[str, Any]]] = None
    batch_enabled: bool = True


@dataclass
class CatalogContext:
    text: str
    stats: dict[str, Any]
    status: str  # ready | building | unavailable | disabled | error
    helper_dir: str = ""  # 给模型代码用的目录；没有可用目录时为空
    notes: list[str] = field(default_factory=list)


@dataclass
class _SourceState:
    filler: tc.IndexFiller
    lock: threading.RLock = field(default_factory=threading.RLock)
    catalog: Optional[tc.Catalog] = None
    catalog_key: Optional[tuple] = None
    knowledge_key: Any = None


def source_identity(source: Mapping[str, Any]) -> str:
    """连接指向哪个库的指纹：端点、项目/库名、Schema。改了凭据不算换库，索引继续可用。"""
    config = source.get("config") if isinstance(source.get("config"), Mapping) else {}
    material = {
        "db_type": str(source.get("db_type") or ""),
        "endpoint": str(config.get("endpoint") or config.get("host") or "").rstrip("/").casefold(),
        "port": str(config.get("port") or ""),
        "database": str(config.get("project") or config.get("database") or "").casefold(),
        "schema": str(config.get("schema") or "").casefold(),
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()[:16]


def source_display_label(source: Mapping[str, Any]) -> str:
    """给人看的名字。MaxCompute 只到项目，不带上含账号标识的连接标签。"""
    db_type = str(source.get("db_type") or "").strip().lower()
    config = source.get("config") if isinstance(source.get("config"), Mapping) else {}
    database = str(config.get("project") or config.get("database") or "").strip()
    if db_type in ("maxcompute", "odps"):
        return f"maxcompute@{database}" if database else "maxcompute"
    label = str(source.get("label") or "").strip()
    if label:
        return label
    return f"{db_type}@{database}" if database else db_type or "database"


def index_directory(config_root: Any, source: Mapping[str, Any]) -> Path:
    digest = hashlib.sha256(str(source.get("id") or "").encode()).hexdigest()[:16]
    return Path(config_root) / "table_catalog" / digest


def _progress_note(progress: Mapping[str, Any], english: bool) -> list[str]:
    total = int(progress.get("total") or 0)
    known = int(progress.get("fields_known") or 0)
    notes: list[str] = []
    error = str(progress.get("names_error") or "").strip()
    if error:
        notes.append(f"The table list could not be read ({error[:80]}); this run only covers tables whose structure was loaded "
                     "before. It is retried automatically." if english else
                     f"表名清单没有取到（{error[:80]}），目前只覆盖之前载入过结构的表；系统会自动重试。")
    if total and known < total:
        percent = int(100 * known / total)
        notes.append(f"Field names are still being indexed in the background: {known} of {total} tables ({percent}%). "
                     "Tables not indexed yet are matched by name, comment and knowledge only." if english else
                     f"字段名索引仍在后台补齐：已知 {known} / {total} 张（{percent}%）；未索引的表只能按表名、注释和知识初判。")
    return notes


class TableCatalogService:
    """每个数据源一份状态；后台补齐每个数据源同一时刻只跑一个。"""

    def __init__(
        self, *, wait_seconds: float = WAIT_SECONDS, fill_seconds: float = FILL_SECONDS,
        names_ttl: float = NAMES_TTL_SECONDS, live_tables: int = LIVE_TABLES, log: Optional[Callable[[str], None]] = None,
        first_wait_seconds: float = FIRST_WAIT_SECONDS,
    ):
        self.wait_seconds = float(wait_seconds)
        self.first_wait_seconds = max(float(wait_seconds), float(first_wait_seconds))
        self.fill_seconds = float(fill_seconds)
        self.names_ttl = float(names_ttl)
        self.live_tables = int(live_tables)
        self.log = log or (lambda message: LOG.info(message))
        self._states: dict[tuple[str, str], _SourceState] = {}
        self._knowledge_stamps: dict[tuple[str, str], Any] = {}
        self._descriptions: dict[str, tuple[tuple[tc.TableDescription, ...], Any]] = {}  # 账户 → （表描述, 戳）
        self._lock = threading.Lock()

    # -- 表业务描述（账户级，由调用方在分析前刷新） --

    def set_descriptions(self, config_root: Any, descriptions: Sequence[tc.TableDescription], stamp: Any = None) -> None:
        """记下账户的表业务描述；之后为每个数据源装配目录时带上它。"""
        with self._lock:
            self._descriptions[str(Path(config_root).resolve())] = (tuple(descriptions), stamp)

    def _descriptions_for(self, config_root: Any, source: Mapping[str, Any]) -> tuple[list[tc.TableDescription], Any]:
        with self._lock:
            stored = self._descriptions.get(str(Path(config_root).resolve()), ((), None))
        return tc.for_source(stored[0], source.get("id")), stored[1]

    # -- 状态与索引 --

    def _state(self, config_root: Any, source: Mapping[str, Any], readers_factory: Callable[[], IndexReaders]) -> _SourceState:
        directory = index_directory(config_root, source)
        key = (str(Path(config_root).resolve()), str(source.get("id") or ""))
        with self._lock:
            state = self._states.get(key)
            if state is None:
                def factory_call(method: str) -> Callable:
                    def call(*args):
                        return getattr(readers_factory(), method)(*args)
                    return call
                filler = tc.IndexFiller(
                    directory / tc.INDEX_FILENAME,
                    list_names=factory_call("list_names"), read_structure=factory_call("read_structure"),
                    batch_read=factory_call("batch_read") if getattr(readers_factory(), "batch_read", None) else None,
                    time_budget=self.fill_seconds, names_ttl=self.names_ttl,
                    log=lambda message: self.log(message),
                )
                state = _SourceState(filler=filler)
                self._states[key] = state
                if len(self._states) > 32:  # 长期运行时只留最近用到的
                    for stale in list(self._states)[: len(self._states) - 32]:
                        self._states.pop(stale, None)
            return state

    def _prepare(
        self, config_root: Any, source: Mapping[str, Any], readers_factory: Callable[[], IndexReaders],
        snapshot: Optional[Mapping[str, Any]], knowledge_entries: Sequence[tc.KnowledgeHint],
        knowledge_stamp: Any, *, wait: float = 0.0,
    ) -> tuple[Optional[tc.Catalog], dict[str, Any], _SourceState]:
        state = self._state(config_root, source, readers_factory)
        filler = state.filler
        with state.lock:
            meta = {"identity": source_identity(source), "label": source_display_label(source),
                    "schema": str((source.get("config") or {}).get("schema") or ""),
                    "db_type": str(source.get("db_type") or "")}
            changed = filler.set_source(meta)  # 同一个数据源改指到了别的库时，旧索引作废
            if snapshot:
                changed = filler.apply_snapshot(snapshot) > 0 or changed
            if changed:
                filler.save()
        filler.request(())  # 有缺的表就在后台补；没有缺的立刻返回
        if wait > 0 and filler.names_stale() and filler.is_running():
            # 表名清单为空，或者只是快照带来的那几张：等后台从数据源取一次表名，最多 wait 秒；
            # 一张表名都没有时等 first_wait_seconds。取不到就把手头的表交给本轮，并在说明里写明。
            budget = self.first_wait_seconds if not filler.names() else wait
            limit = time.monotonic() + budget
            while time.monotonic() < limit and filler.names_stale() and filler.is_running():
                time.sleep(0.2)
        if not filler.names():
            return None, filler.progress(), state
        descriptions, description_stamp = self._descriptions_for(config_root, source)
        key = (tc.file_stamp(filler.path), str((snapshot or {}).get("refreshed_at") or ""), knowledge_stamp, description_stamp)
        with state.lock:
            if state.catalog is None or state.catalog_key != key:
                state.catalog = tc.catalog_from_index(
                    {**filler.state(), "source": {"label": meta["label"], "schema": meta["schema"]}}, knowledge_entries,
                    descriptions,
                )
                state.catalog_key = key
        return state.catalog, filler.progress(), state

    def _export_knowledge(self, config_root: Any, source: Mapping[str, Any], entries: Sequence[tc.KnowledgeHint],
                          knowledge_stamp: Any) -> None:
        """把离线知识的表、字段释义和表业务描述写成文本文件，模型代码里的 search_knowledge 只读这个文件。"""
        key = (str(Path(config_root).resolve()), str(source.get("id") or ""))
        descriptions, description_stamp = self._descriptions_for(config_root, source)
        stamp = (knowledge_stamp, description_stamp)  # 表描述变了也要重写
        with self._lock:
            if self._knowledge_stamps.get(key) == stamp:
                return
        path = index_directory(config_root, source) / tc.KNOWLEDGE_FILENAME
        payload = tc.knowledge_payload(entries, descriptions)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temporary, path)
        with self._lock:
            self._knowledge_stamps[key] = stamp

    # -- 对外 --

    def context(
        self, *, config_root: Any, source: Mapping[str, Any], queries: Sequence[str], english: bool,
        readers_factory: Optional[Callable[[], IndexReaders]], snapshot: Optional[Mapping[str, Any]],
        knowledge_entries: Sequence[tc.KnowledgeHint], knowledge_search: Optional[Callable[[str, int], list]] = None,
        knowledge_stamp: Any = None, total_chars: Optional[int] = None,
    ) -> CatalogContext:
        """给一次分析装配表目录上下文。目录不可用时返回说明，不抛异常。"""
        if readers_factory is None:
            return CatalogContext("", {}, "disabled")
        try:
            catalog, progress, state = self._prepare(
                config_root, source, readers_factory, snapshot, knowledge_entries, knowledge_stamp,
                wait=self.wait_seconds,
            )
            if catalog is None:
                return CatalogContext(BUILDING_NOTE_EN if english else BUILDING_NOTE_ZH, dict(progress), "building")
            terms = tc.QueryTerms()
            query = ""
            for candidate_query in queries:
                query = str(candidate_query or "")
                terms = tc.tokenize_query(query)
                if not terms.empty:
                    break
            hit_hints: list[tc.KnowledgeHint] = []
            if knowledge_search is not None and query.strip():
                for hit in knowledge_search(query.strip()[:1000], 20) or ():
                    if isinstance(hit, Mapping) and hit.get("table_name"):
                        hit_hints.append(tc.KnowledgeHint(
                            str(hit.get("table_name") or ""), str(hit.get("field_name") or ""),
                            str(hit.get("description") or ""), str(hit.get("data_type") or ""),
                        ))
            terms = tc.expand_terms(terms, hit_hints)
            candidates = tc.select_candidates(catalog, terms, MAX_CANDIDATES) if not terms.empty else []
            priority = [item.table.name for item in candidates if not item.table.fields_known][: self.live_tables]
            if priority and self.wait_seconds > 0:
                filler = state.filler
                filler.request(priority)
                if filler.wait_for(priority, self.wait_seconds):
                    filler.save()  # 让候选表的字段进入索引，下面的目录按新索引重建
                    catalog, progress, state = self._prepare(
                        config_root, source, readers_factory, snapshot, knowledge_entries, knowledge_stamp,
                    )
                    candidates = tc.select_candidates(catalog, terms, MAX_CANDIDATES)
            text, stats = tc.render_context(catalog, terms, english=english, total_chars=total_chars)
            notes = _progress_note(progress, english)
            if notes:
                text += "\n\n" + "\n".join("- " + note for note in notes)
                stats["notes"] = notes
            stats["progress"] = {key: progress.get(key) for key in ("total", "fields_known", "coverage", "failed", "batch")}
            # 字段还没读全就是“补齐中”：候选表的字段恰好都已知，也不代表整个项目的目录已经建好。
            incomplete = (any(not item.table.fields_known for item in candidates)
                          or int(progress.get("fields_known") or 0) < int(progress.get("total") or 0)
                          or bool(progress.get("names_error")))
            self._export_knowledge(config_root, source, knowledge_entries, knowledge_stamp)
            return CatalogContext(
                text, stats, "building" if incomplete else "ready", helper_dir=str(index_directory(config_root, source)),
            )
        except Exception:
            LOG.warning("Table catalog context unavailable; keeping the existing analysis path", exc_info=True)
            return CatalogContext("", {}, "error")

    def catalog_for(
        self, *, config_root: Any, source: Mapping[str, Any], readers_factory: Optional[Callable[[], IndexReaders]],
        snapshot: Optional[Mapping[str, Any]], knowledge_entries: Sequence[tc.KnowledgeHint], knowledge_stamp: Any = None,
    ) -> Optional[tc.Catalog]:
        """只取现成的目录（不等后台补齐），给浏览与检索接口用。"""
        if readers_factory is None:
            return None
        catalog, _progress, _state = self._prepare(
            config_root, source, readers_factory, snapshot, knowledge_entries, knowledge_stamp,
        )
        return catalog

    def search(
        self, *, config_root: Any, source: Mapping[str, Any], query: str, expand: bool = True,
        limit: int = 50, offset: int = 0, readers_factory: Optional[Callable[[], IndexReaders]],
        snapshot: Optional[Mapping[str, Any]], knowledge_entries: Sequence[tc.KnowledgeHint],
        knowledge_stamp: Any = None,
    ) -> dict[str, Any]:
        """“数据字典”里的数据表检索。只读账户目录里的索引，不访问数据源。"""
        if readers_factory is None:
            return {"ok": False, "error": "这类数据源暂不支持表目录检索", "total": 0, "offset": offset, "limit": limit, "items": []}
        try:
            catalog, progress, _state = self._prepare(
                config_root, source, readers_factory, snapshot, knowledge_entries, knowledge_stamp,
            )
            if catalog is None:
                return {"ok": False, "error": "表目录正在后台建立，稍后再试", "total": 0, "offset": offset,
                        "limit": limit, "items": [], "progress": dict(progress)}
            result = tc.search_catalog(catalog, query, expand=expand, limit=limit, offset=offset)
            result["progress"] = dict(progress)
            result["source_label"] = source_display_label(source)
            result["schema"] = catalog.schema
            return result
        except Exception:
            LOG.warning("Table catalog search failed", exc_info=True)
            return {"ok": False, "error": "表目录检索暂不可用", "total": 0, "offset": offset, "limit": limit, "items": []}

    def describe(
        self, *, config_root: Any, source: Mapping[str, Any], name: str, readers_factory: Optional[Callable[[], IndexReaders]],
        snapshot: Optional[Mapping[str, Any]], knowledge_entries: Sequence[tc.KnowledgeHint], knowledge_stamp: Any = None,
    ) -> dict[str, Any]:
        if readers_factory is None:
            return {"ok": False, "error": "这类数据源暂不支持表目录检索"}
        try:
            catalog, _progress, _state = self._prepare(
                config_root, source, readers_factory, snapshot, knowledge_entries, knowledge_stamp,
            )
            if catalog is None:
                return {"ok": False, "error": "表目录正在后台建立，稍后再试"}
            table = catalog.locate(name)
            if table is None:
                return {"ok": False, "error": f"表目录里没有唯一对应的“{name}”"}
            return {
                "ok": True, "name": table.name, "comment": table.comment, "fields_known": table.fields_known,
                "column_count": table.column_count, "partition_keys": list(table.partition_keys),
                "size": table.size, "modified": table.modified,
                "description": tc.description_content(table.description) if table.description is not None else None,
                "description_status": table.description.status if table.description is not None else "",
                "columns": [{"name": column.name, "type": column.type, "comment": column.comment,
                             "note": {"meaning": table.field_notes.get(column.name.casefold(), ("", ""))[0],
                                      "codes": table.field_notes.get(column.name.casefold(), ("", ""))[1]}
                             if column.name.casefold() in table.field_notes else None,
                             "is_partition": column.is_partition} for column in (table.columns or ())],
            }
        except Exception:
            LOG.warning("Table catalog describe failed", exc_info=True)
            return {"ok": False, "error": "表目录读取暂不可用"}

    def progress(
        self, *, config_root: Any, source: Mapping[str, Any], readers_factory: Optional[Callable[[], IndexReaders]],
        snapshot: Optional[Mapping[str, Any]], knowledge_entries: Sequence[tc.KnowledgeHint], knowledge_stamp: Any = None,
        start: bool = False,
    ) -> dict[str, Any]:
        """索引进度；``start`` 时顺带启动后台补齐。"""
        if readers_factory is None:
            return {"ok": False, "error": "这类数据源暂不支持表目录", "supported": False}
        try:
            catalog, progress, state = self._prepare(
                config_root, source, readers_factory, snapshot, knowledge_entries, knowledge_stamp,
                wait=self.wait_seconds if start else 0.0,
            )
            if start:
                state.filler.request(())
            described = catalog.coverage() if catalog is not None else {}
            return {"ok": True, "supported": True, "source_label": source_display_label(source),
                    "running": state.filler.is_running(), "progress": dict(progress),
                    "names_stale": state.filler.names_stale(), "catalog_ready": catalog is not None,
                    # 有表业务描述的表数，给“数据表检索”页的概览用
                    "descriptions": {
                        "with_description": int(described.get("with_description") or 0),
                        "confirmed_descriptions": int(described.get("confirmed_descriptions") or 0),
                    }}
        except Exception:
            LOG.warning("Table catalog progress unavailable", exc_info=True)
            return {"ok": False, "error": "表目录进度暂不可用", "supported": True}
