"""Project-owned offline knowledge with per-document atomic revision updates."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path, PurePosixPath, PureWindowsPath
import sqlite3
import tempfile
from typing import Iterable, Mapping, Optional
from uuid import uuid4

from .models import KnowledgeEntry, KnowledgeImportError, MAX_FILE_BYTES, PARSER_VERSION, ParseResult
from .interpretation import LLMLayoutInterpreter
from .parsers import parse_file
from . import schema, search


LOGGER = logging.getLogger(__name__)
MAX_NAMESPACE_CHARS = 100
MAX_SOURCE_PATH_CHARS = 2048
RETAINED_WARNING = "本次导入失败，已保留上次成功版本，旧知识仍可检索。"
_ENTRY_INSERT = """
INSERT INTO entries (
    document_id, kind, title, text, table_name, field_name, data_type,
    description, code_values, sheet_name, row_number, confidence
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
_RECONCILIATION_RUN_PREFIX = "database_reconciliation.run."
_RECONCILIATION_INDEX_KEY = "database_reconciliation.runs"
_RECONCILIATION_MAX_RUNS = 20
_RECONCILIATION_MAX_REPORT_BYTES = 8 * 1024 * 1024


def _namespace(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_NAMESPACE_CHARS:
        raise ValueError("知识域名称不能为空且最多为 100 个字符。")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("知识域名称不能包含控制字符。")
    return value.strip()


def _source_path(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_SOURCE_PATH_CHARS:
        raise ValueError("文件相对路径无效。")
    normalized = value.replace("\\", "/")
    if (PurePosixPath(normalized).is_absolute() or PureWindowsPath(value).drive
            or any(part in (".", "..") for part in normalized.split("/"))
            or any(char == ":" or ord(char) < 32 or ord(char) == 127 for char in normalized)):
        raise ValueError("来源必须是安全的相对路径。")
    return str(PurePosixPath(normalized))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _document(row) -> Optional[dict]:
    return {**dict(row), "warnings": json.loads(row["warnings"])} if row is not None else None


def _find(connection, source_path: str, namespace: str) -> Optional[dict]:
    if connection is None:
        return None
    row = connection.execute(
        "SELECT * FROM documents WHERE namespace = ? AND source_path = ?", (namespace, source_path)
    ).fetchone()
    return _document(row)


def _enabled(connection) -> bool:
    row = connection.execute("SELECT value FROM settings WHERE key = 'enabled'").fetchone()
    return row is None or row[0] == "true"


def _import_result(document: dict, status: str) -> dict:
    return {
        "source_path": document["source_path"], "namespace": document["namespace"],
        "status": status, "document_id": document["id"], "entry_count": document["entry_count"],
        "warnings": list(document["warnings"]), "error": document["error"],
    }


def _read_source(path: Path) -> bytes:
    if path.is_symlink():
        raise KnowledgeImportError("文件不能是符号链接。", "unsafe_path")
    with path.open("rb") as source:
        data = source.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise KnowledgeImportError("单个文件超过 32 MiB，请拆分后重试。", "file_too_large")
    return data


def _parse_snapshot(
    data: bytes, filename: str, interpreter: Optional[LLMLayoutInterpreter], understanding: str,
) -> ParseResult:
    # Parse exactly the bytes whose digest was recorded, even during concurrent file edits.
    with tempfile.TemporaryDirectory(prefix="deepanalyze-knowledge-parse-") as directory:
        snapshot = Path(directory) / filename
        snapshot.write_bytes(data)
        parsed = (
            parse_file(snapshot)
            if interpreter is None and understanding == "rules"
            else parse_file(snapshot, interpreter, understanding)
        )
    if not parsed.entries:
        raise KnowledgeImportError("没有可导入的知识内容，请检查文件中的表头和正文。", "empty_content")
    return parsed


def _delete_entries(connection: sqlite3.Connection, document_id: int) -> None:
    connection.execute(
        "DELETE FROM entry_fts WHERE rowid IN (SELECT id FROM entries WHERE document_id = ?)",
        (document_id,),
    )
    connection.execute("DELETE FROM entries WHERE document_id = ?", (document_id,))


def _insert_entry(connection: sqlite3.Connection, document_id: int, entry: KnowledgeEntry) -> None:
    cursor = connection.execute(_ENTRY_INSERT, (
        document_id, entry.kind, entry.title, entry.text, entry.table_name, entry.field_name,
        entry.data_type, entry.description, entry.code_values, entry.sheet_name,
        entry.row_number, entry.confidence,
    ))
    identifiers = " ".join((entry.table_name, entry.field_name, entry.code_values))
    content = " ".join((entry.text, entry.description, entry.data_type, entry.sheet_name))
    connection.execute(
        "INSERT INTO entry_fts(rowid, title_terms, identifier_terms, text_terms) VALUES (?, ?, ?, ?)",
        (cursor.lastrowid, search.index_terms(entry.title), search.index_terms(identifiers), search.index_terms(content)),
    )


def _ensure_document(connection, source_path: str, namespace: str) -> dict:
    connection.execute(
        "INSERT INTO documents(namespace, source_path, filename, status, updated_at) "
        "VALUES (?, ?, ?, 'failed', ?) ON CONFLICT(namespace, source_path) DO NOTHING",
        (namespace, source_path, PurePosixPath(source_path).name, _now()),
    )
    return _find(connection, source_path, namespace)


def _same_content(document: Optional[dict], digest: str, parser_version: str = PARSER_VERSION) -> bool:
    return bool(document and document["status"] == "ready"
                and document["sha256"] == digest and document["parser_version"] == parser_version)


def _parser_stamp(understanding: str, interpreter: Optional[LLMLayoutInterpreter]) -> str:
    if understanding == "rules" and interpreter is None:
        return PARSER_VERSION
    identity = interpreter.cache_key if interpreter is not None else "none"
    return "{}:{}:{}".format(PARSER_VERSION, understanding, identity)


def _reconciliation_run_id(value: object) -> str:
    normalized = str(value or "").strip()
    if len(normalized) != 32 or any(character not in "0123456789abcdef" for character in normalized):
        raise ValueError("探查报告标识无效。")
    return normalized


def _reconciliation_json(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("探查报告格式无效。")
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        decoded = json.loads(encoded)
    except (TypeError, ValueError) as error:
        raise ValueError("探查报告无法保存。") from error
    if len(encoded.encode("utf-8")) > _RECONCILIATION_MAX_REPORT_BYTES:
        raise ValueError("探查报告过大，请缩小数据源范围后重试。")
    findings = decoded.get("findings")
    if not isinstance(findings, list) or len(findings) > 20_000:
        raise ValueError("探查报告中的订正项数量无效。")
    if not isinstance(decoded.get("source_id"), str) or not decoded["source_id"].strip() or len(decoded["source_id"]) > 200:
        raise ValueError("探查报告缺少有效的数据源标识。")
    return decoded


def _read_reconciliation_run(connection: sqlite3.Connection, run_id: str) -> Optional[dict]:
    row = connection.execute("SELECT value FROM settings WHERE key=?", (_RECONCILIATION_RUN_PREFIX + run_id,)).fetchone()
    if row is None:
        return None
    try:
        report = json.loads(row[0])
    except (TypeError, ValueError):
        return None
    return _reconciliation_json(report) if isinstance(report, dict) else None


def _write_reconciliation_run(connection: sqlite3.Connection, report: dict) -> None:
    encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    connection.execute(
        "INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (_RECONCILIATION_RUN_PREFIX + report["id"], encoded),
    )
    index_row = connection.execute("SELECT value FROM settings WHERE key=?", (_RECONCILIATION_INDEX_KEY,)).fetchone()
    try:
        existing = json.loads(index_row[0]) if index_row is not None else []
    except (TypeError, ValueError):
        existing = []
    summary = {
        "id": report["id"], "source_id": report["source_id"], "source_label": report.get("source_label", ""),
        "created_at": report["created_at"], "status": report.get("status", "pending"),
        "summary": report.get("summary", {}),
    }
    runs = [summary, *(item for item in existing if isinstance(item, dict) and item.get("id") != report["id"])][:_RECONCILIATION_MAX_RUNS]
    connection.execute(
        "INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (_RECONCILIATION_INDEX_KEY, json.dumps(runs, ensure_ascii=False, separators=(",", ":"))),
    )


def _observation_entry(source_label: str, observation: dict, row_number: int) -> KnowledgeEntry:
    table_name = str(observation.get("table_name") or "").strip()
    field_name = str(observation.get("field_name") or "").strip()
    kind = str(observation.get("kind") or "field").strip()
    if kind == "table":
        description = str(observation.get("description") or "").strip()
        facts = "当前数据库已探查到该表；受限样本行数={}".format(int(observation.get("sample_rows") or 0))
        text = "数据源：{}；{}{}".format(source_label, facts, "；表说明：" + description if description else "")
        return KnowledgeEntry(
            kind="table", title=table_name + "（数据库探查订正）", text=text, table_name=table_name,
            description=description or facts, sheet_name="数据库探查订正", row_number=row_number,
            confidence="database_observed",
        )
    data_type = str(observation.get("data_type") or "").strip()
    description = str(observation.get("description") or "").strip()
    nullable = "是" if bool(observation.get("nullable", True)) else "否"
    primary_key = "是" if bool(observation.get("is_pk", False)) else "否"
    profile = "受限样本={}，空值={}，不同值={}".format(
        int(observation.get("sample_rows") or 0), int(observation.get("null_count") or 0),
        int(observation.get("distinct_count") or 0),
    )
    facts = "当前数据库类型={}；可空={}；主键={}；{}".format(data_type or "未知", nullable, primary_key, profile)
    text = "数据源：{}；{}{}".format(source_label, facts, "；字段说明：" + description if description else "")
    return KnowledgeEntry(
        kind="field", title="{}.{}（数据库探查订正）".format(table_name, field_name), text=text,
        table_name=table_name, field_name=field_name, data_type=data_type,
        description=(description + "；" if description else "") + facts,
        sheet_name="数据库探查订正", row_number=row_number, confidence="database_observed",
    )


def _database_snapshot_entries(source_label: str, table: Mapping[str, object], row_number: int) -> tuple:
    """Create factual entries from one live table without retaining row values."""
    table_name = str(table.get("name") or table.get("table_name") or "").strip()
    if not table_name:
        return ()
    description = str(table.get("comment") or "").strip()
    business_table_name = str(table.get("business_table_name") or "").strip()
    sample_rows = max(0, int(table.get("sample_rows") or 0))
    sample_state = str(table.get("sample_state") or "unavailable").strip()
    primary_key = "、".join(str(item) for item in table.get("primary_key") or () if str(item).strip())
    foreign_keys = tuple(item for item in table.get("foreign_keys") or () if isinstance(item, Mapping))
    unique_constraints = tuple(item for item in table.get("unique_constraints") or () if isinstance(item, (list, tuple)))
    indexes = tuple(item for item in table.get("indexes") or () if isinstance(item, Mapping))
    foreign_key_text = "；".join(
        "{}→{}.{}".format(
            "、".join(str(value) for value in item.get("columns") or () if str(value).strip()) or "未知字段",
            str(item.get("referred_schema") or "").strip() + ("." if item.get("referred_schema") else "") + str(item.get("referred_table") or "未知表").strip(),
            "、".join(str(value) for value in item.get("referred_columns") or () if str(value).strip()) or "未知字段",
        ) for item in foreign_keys
    )
    unique_text = "；".join("、".join(str(value) for value in item if str(value).strip()) for item in unique_constraints)
    index_text = "；".join(
        "{}({}){}".format(
            str(item.get("name") or "未命名索引"), "、".join(str(value) for value in item.get("columns") or () if str(value).strip()),
            "[唯一]" if bool(item.get("unique", False)) else "",
        ) for item in indexes
    )
    constraints = "主键={}".format(primary_key or "无")
    constraints += "；外键={}".format(foreign_key_text) if foreign_key_text else "；外键=无"
    constraints += "；唯一约束={}".format(unique_text) if unique_text else "；唯一约束=无"
    constraints += "；索引={}".format(index_text) if index_text else "；索引=无"
    existence = "已读取 {} 行受限样本".format(sample_rows) if sample_state == "read" else (
        "未发现样本行" if sample_state == "empty" else "样本存在性未能读取"
    )
    table_facts = "当前数据库已探查到该表；{}；{}".format(existence, constraints)
    if business_table_name and business_table_name.casefold() != table_name.casefold():
        table_facts += "；对应离线业务表名={}".format(business_table_name)
    entries = [KnowledgeEntry(
        kind="table", title=table_name + "（数据库全量探查）",
        text="数据源：{}；{}{}".format(source_label, table_facts, "；表说明：" + description if description else ""),
        table_name=table_name, description=(description + "；" if description else "") + table_facts,
        sheet_name="数据库全量探查", row_number=row_number, confidence="database_observed",
    )]
    for column_index, raw_column in enumerate(table.get("columns") or (), start=1):
        if not isinstance(raw_column, Mapping):
            continue
        field_name = str(raw_column.get("name") or "").strip()
        if not field_name:
            continue
        data_type = str(raw_column.get("type") or "").strip()
        field_description = str(raw_column.get("comment") or raw_column.get("definition") or "").strip()
        nullable = "是" if bool(raw_column.get("nullable", True)) else "否"
        is_primary = "是" if bool(raw_column.get("is_pk", False)) else "否"
        facts = "当前数据库类型={}；可空={}；主键={}；所属表样本状态={}".format(
            data_type or "未知", nullable, is_primary, existence,
        )
        entries.append(KnowledgeEntry(
            kind="field", title="{}.{}（数据库全量探查）".format(table_name, field_name),
            text="数据源：{}；{}{}".format(source_label, facts, "；字段说明：" + field_description if field_description else ""),
            table_name=table_name, field_name=field_name, data_type=data_type,
            description=(field_description + "；" if field_description else "") + facts,
            sheet_name="数据库全量探查", row_number=row_number + column_index,
            confidence="database_observed",
        ))
    return tuple(entries)


@dataclass(frozen=True)
class KnowledgeStore:
    root: Path

    @property
    def db_path(self) -> Path:
        return Path(self.root) / schema.DATABASE_NAME

    def ingest_file(
        self, path: Path, source_path: str = "", namespace: str = "default",
        interpreter: Optional[LLMLayoutInterpreter] = None, understanding: str = "rules",
    ) -> dict:
        path = Path(path)
        namespace, source_path = _namespace(namespace), _source_path(source_path or path.name)
        digest, size = "", 0
        parser_version = _parser_stamp(understanding, interpreter)
        try:
            size = path.stat().st_size
            data = _read_source(path)
            digest, size = hashlib.sha256(data).hexdigest(), len(data)
            with schema.connect(self.root) as connection:
                existing = _find(connection, source_path, namespace)
            if _same_content(existing, digest, parser_version):
                return _import_result(existing, "unchanged")
            parsed = _parse_snapshot(data, PurePosixPath(source_path).name, interpreter, understanding)
            return self._replace_document(source_path, namespace, digest, size, parsed, parser_version)
        except KnowledgeImportError as error:
            status = "needs_conversion" if error.code == "needs_conversion" else "failed"
            return self._record_failure(source_path, namespace, digest, size, str(error), status)
        except (OSError, sqlite3.Error, ValueError, TypeError) as error:
            LOGGER.warning("Business knowledge import failed (%s)", type(error).__name__, exc_info=True)
            message = "文件导入失败，请检查文件格式、读取权限及本机存储空间后重试。"
            return self._record_failure(source_path, namespace, digest, size, message, "failed")

    def _replace_document(
        self, source_path: str, namespace: str, digest: str, size: int,
        parsed: ParseResult, parser_version: str,
    ) -> dict:
        with schema.connect(self.root, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = _ensure_document(connection, source_path, namespace)
            if _same_content(previous, digest, parser_version):
                return _import_result(previous, "unchanged")
            _delete_entries(connection, previous["id"])
            for entry in parsed.entries:
                _insert_entry(connection, previous["id"], entry)
            connection.execute(
                "UPDATE documents SET sha256=?, byte_size=?, parser_version=?, detected_format=?, "
                "status='ready', entry_count=?, warnings=?, error='', updated_at=?, revision=?, "
                "last_attempt_sha256=? WHERE id=?",
                (digest, size, parser_version, parsed.detected_format, len(parsed.entries),
                 json.dumps(parsed.warnings, ensure_ascii=False), _now(), previous["revision"] + 1,
                 digest, previous["id"]),
            )
            document = _find(connection, source_path, namespace)
            return _import_result(document, "updated" if previous["revision"] else "imported")

    def _record_failure(self, source_path: str, namespace: str, digest: str, size: int, error: str, status: str) -> dict:
        with schema.connect(self.root, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = _ensure_document(connection, source_path, namespace)
            warnings = tuple(previous["warnings"])
            warnings = tuple(dict.fromkeys((*warnings, RETAINED_WARNING))) if previous["revision"] else warnings
            connection.execute(
                "UPDATE documents SET status=?, warnings=?, error=?, updated_at=?, last_attempt_sha256=?, "
                "sha256=?, byte_size=?, parser_version=? WHERE id=?",
                (status, json.dumps(warnings, ensure_ascii=False), error, _now(), digest,
                 previous["sha256"] if previous["revision"] else digest,
                 previous["byte_size"] if previous["revision"] else size,
                 previous["parser_version"] if previous["revision"] else PARSER_VERSION, previous["id"]),
            )
            return _import_result(_find(connection, source_path, namespace), status)

    def stats(self) -> dict:
        empty = {
            "documents": 0, "ready_documents": 0, "failed_documents": 0, "entries": 0,
            "tables": 0, "fields": 0, "rules": 0, "enabled": True, "namespaces": [],
            "fts_available": schema.fts_available(), "parser_version": PARSER_VERSION,
        }
        with schema.connect(self.root) as connection:
            if connection is None:
                return empty
            documents = connection.execute(
                "SELECT count(*) AS documents, coalesce(sum(status='ready'),0) AS ready_documents, "
                "coalesce(sum(status<>'ready'),0) AS failed_documents FROM documents"
            ).fetchone()
            counts = connection.execute(
                "SELECT count(*) AS entries, coalesce(sum(kind='field'),0) AS fields, "
                "coalesce(sum(kind IN ('rule','business_rule')),0) AS rules FROM entries"
            ).fetchone()
            tables = connection.execute(
                "SELECT count(*) FROM (SELECT DISTINCT d.namespace,e.table_name FROM entries e "
                "JOIN documents d ON d.id=e.document_id WHERE e.table_name<>'')"
            ).fetchone()[0]
            namespaces = connection.execute("SELECT DISTINCT namespace FROM documents ORDER BY namespace")
            return {**empty, **dict(documents), **dict(counts), "tables": tables,
                    "namespaces": [row[0] for row in namespaces], "enabled": _enabled(connection)}

    def list_documents(self, limit: int = 50, offset: int = 0, namespace: Optional[str] = None, status: Optional[str] = None) -> dict:
        search.validate_limit(limit, 100)
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("分页偏移量必须是非负整数。")
        namespace = _namespace(namespace) if namespace is not None else None
        if status is not None and (not isinstance(status, str) or len(status) > 30):
            raise ValueError("文档状态筛选条件无效。")
        conditions = tuple((column, value) for column, value in (("namespace", namespace), ("status", status)) if value is not None)
        where = " WHERE " + " AND ".join(column + "=?" for column, _ in conditions) if conditions else ""
        values = tuple(value for _, value in conditions)
        with schema.connect(self.root) as connection:
            if connection is None:
                return {"documents": [], "total": 0}
            total = connection.execute("SELECT count(*) FROM documents" + where, values).fetchone()[0]
            rows = connection.execute(
                "SELECT * FROM documents" + where + " ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                (*values, limit, offset),
            )
            return {"documents": [_document(row) for row in rows], "total": total}

    def search(self, query: str, limit: int = 10, namespace: Optional[str] = None) -> list:
        expression = search.match_expression(query)
        search.validate_limit(limit)
        namespace = _namespace(namespace) if namespace is not None else None
        if not expression:
            return []
        with schema.connect(self.root) as connection:
            return [] if connection is None else search.retrieve(connection, expression, limit, namespace)

    def search_scoped(self, query: str, scope: str = "all", limit: int = 50, namespace: Optional[str] = None) -> list:
        """Search one metadata dimension for the progressive review interface."""
        expression = search.match_expression(query)
        search.validate_scope(scope)
        search.validate_limit(limit)
        namespace = _namespace(namespace) if namespace is not None else None
        if not expression:
            return []
        with schema.connect(self.root) as connection:
            return [] if connection is None else search.retrieve_scoped(connection, query.strip(), scope, limit, namespace)

    def preview_table_records(self, query: str, offset: int = 0) -> dict:
        """List imported table names matched exclusively by table_name, ten per page."""
        normalized = search.table_name_query(query)
        with schema.connect(self.root) as connection:
            if connection is None:
                return {"table_total": 0, "offset": offset, "limit": search.TABLE_NAME_PAGE_SIZE, "tables": []}
            return search.table_name_page(connection, normalized, offset)

    def preview_table_structure(self, table_name: str) -> Optional[dict]:
        """Read every extracted field for one exact table chosen from the candidate list."""
        normalized = search.table_name_query(table_name)
        with schema.connect(self.root) as connection:
            return None if connection is None else search.table_structure(connection, normalized)

    def schema_entries(self, limit: int = 100_000, include_observed: bool = True) -> list:
        """Read factual schema records for reconciliation without using a user query.

        ``include_observed=False`` keeps only uploaded material, leaving out the physical
        structures observed from a database, for callers that need business meanings.
        """
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100_000:
            raise ValueError("探查比对的知识条数必须介于 1 和 100000 之间。")
        observed_filter = "" if include_observed else "AND e.confidence<>'database_observed' AND d.source_path NOT LIKE 'database-exploration/%' "
        with schema.connect(self.root) as connection:
            if connection is None:
                return []
            rows = connection.execute(
                "SELECT e.kind,e.table_name,e.field_name,e.data_type,e.description "
                "FROM entries e JOIN documents d ON d.id=e.document_id "
                "WHERE d.status='ready' AND e.table_name<>'' AND e.kind IN ('table','field') "
                f"{observed_filter}ORDER BY e.id DESC LIMIT ?",
                (limit,),
            )
            return [dict(row) for row in rows]

    def known_table_names(self, limit: int = 100_000) -> tuple:
        """Return distinct imported table names for physical-name alias reconciliation."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100_000:
            raise ValueError("数据表名数量上限必须介于 1 和 100000 之间。")
        with schema.connect(self.root) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT table_name FROM entries WHERE table_name<>'' AND confidence<>'database_observed' "
                "GROUP BY lower(table_name) ORDER BY length(table_name) DESC, table_name LIMIT ?",
                (limit,),
            )
            return tuple(str(row[0]) for row in rows if str(row[0] or "").strip())

    def create_reconciliation_run(self, report: dict) -> dict:
        """Persist a server-produced report for later review and explicit confirmation."""
        normalized = _reconciliation_json(report)
        run = {
            **normalized,
            "id": uuid4().hex,
            "created_at": _now(),
            "status": "pending",
            "applied_at": "",
            "applied_document_id": None,
        }
        with schema.connect(self.root, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            _write_reconciliation_run(connection, run)
        return run

    def get_reconciliation_run(self, run_id: str) -> Optional[dict]:
        identifier = _reconciliation_run_id(run_id)
        with schema.connect(self.root) as connection:
            return None if connection is None else _read_reconciliation_run(connection, identifier)

    def apply_reconciliation_run(self, run_id: str, finding_ids: tuple) -> dict:
        """Append selected database facts as a new traceable source; never edit uploads."""
        identifier = _reconciliation_run_id(run_id)
        selected = tuple(dict.fromkeys(
            str(value or "").strip() for value in finding_ids
            if isinstance(value, str) and str(value).strip()
        ))
        if not selected or len(selected) > 20_000 or any(len(value) > 160 for value in selected):
            raise ValueError("请至少选择一项有效的订正建议。")
        run = self.get_reconciliation_run(identifier)
        if run is None:
            raise LookupError("未找到该探查报告。")
        if run.get("status") == "applied":
            return {"id": identifier, "status": "applied", "applied": 0, "document_id": run.get("applied_document_id")}
        findings = run.get("findings") if isinstance(run.get("findings"), list) else []
        choices = [
            item for item in findings
            if isinstance(item, dict) and item.get("id") in selected and item.get("action") == "append_observation"
            and isinstance(item.get("observation"), dict)
        ]
        if not choices:
            raise ValueError("选择项中没有可采纳的数据库结构订正建议。")
        source_label = str(run.get("source_label") or run.get("source_id") or "数据库").strip()
        entries = tuple(_observation_entry(source_label, item["observation"], index + 1) for index, item in enumerate(choices))
        source_segment = hashlib.sha256(str(run["source_id"]).encode("utf-8")).hexdigest()[:16]
        source_path = "database-exploration/{}/{}.json".format(source_segment, identifier)
        payload = json.dumps({"source": run["source_id"], "findings": choices}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        result = self._replace_document(
            source_path, "数据库探查订正", hashlib.sha256(payload).hexdigest(), len(payload),
            ParseResult(entries=entries, detected_format="database_reconciliation"), "database_exploration_v1",
        )
        updated = {**run, "status": "applied", "applied_at": _now(), "applied_document_id": result["document_id"]}
        with schema.connect(self.root, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            _write_reconciliation_run(connection, updated)
        return {"id": identifier, "status": "applied", "applied": len(entries), "document_id": result["document_id"]}

    def sync_database_snapshot(
        self, source_id: str, source_label: str, tables: Iterable[Mapping[str, object]],
        sample_row_limit: int, tables_available: int,
    ) -> dict:
        """Replace one source's full live-schema snapshot while preserving uploaded documents.

        ``tables`` is consumed inside the SQLite write transaction so callers may stream a
        large database rather than assembling every column in memory.  Only metadata and
        sample existence counts are stored; values from the connected database never enter
        the offline knowledge database.
        """
        normalized_source = str(source_id or "").strip()
        normalized_label = str(source_label or normalized_source).strip()
        if not normalized_source or len(normalized_source) > 200:
            raise ValueError("数据源标识无效。")
        if not normalized_label or len(normalized_label) > 300:
            raise ValueError("数据源名称无效。")
        if isinstance(sample_row_limit, bool) or not isinstance(sample_row_limit, int) or not 1 <= sample_row_limit <= 10:
            raise ValueError("全量探查样本行数必须介于 1 和 10 之间。")
        if isinstance(tables_available, bool) or not isinstance(tables_available, int) or tables_available < 0:
            raise ValueError("可探查表数量无效。")
        source_segment = hashlib.sha256(normalized_source.encode("utf-8")).hexdigest()[:16]
        source_path = "database-exploration/{}/current.json".format(source_segment)
        digest = hashlib.sha256()
        digest.update(normalized_source.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(sample_row_limit).encode("ascii"))
        synced_tables = synced_fields = sampled_tables = empty_tables = 0
        with schema.connect(self.root, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = _ensure_document(connection, source_path, "数据库探查订正")
            _delete_entries(connection, previous["id"])
            for table_number, raw_table in enumerate(tables, start=1):
                if not isinstance(raw_table, Mapping):
                    continue
                table = dict(raw_table)
                table_name = str(table.get("name") or table.get("table_name") or "").strip()
                if not table_name:
                    continue
                encoded = json.dumps(table, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
                digest.update(encoded)
                digest.update(b"\n")
                entries = _database_snapshot_entries(normalized_label, table, table_number * 100_000)
                if not entries:
                    continue
                for entry in entries:
                    _insert_entry(connection, previous["id"], entry)
                synced_tables += 1
                synced_fields += max(0, len(entries) - 1)
                if str(table.get("sample_state") or "") == "read":
                    sampled_tables += 1
                elif str(table.get("sample_state") or "") == "empty":
                    empty_tables += 1
            snapshot_digest = digest.hexdigest()
            connection.execute(
                "UPDATE documents SET sha256=?, byte_size=?, parser_version=?, detected_format=?, "
                "status='ready', entry_count=?, warnings=?, error='', updated_at=?, revision=?, "
                "last_attempt_sha256=? WHERE id=?",
                (snapshot_digest, 0, "database_exploration_v2", "database_full_sync",
                 synced_tables + synced_fields, json.dumps([], ensure_ascii=False), _now(), previous["revision"] + 1,
                 snapshot_digest, previous["id"]),
            )
            document = _find(connection, source_path, "数据库探查订正")
        return {
            "source_id": normalized_source, "source_label": normalized_label,
            "tables_available": tables_available, "tables_synced": synced_tables,
            "fields_synced": synced_fields, "sampled_tables": sampled_tables,
            "empty_tables": empty_tables, "sample_row_limit": sample_row_limit,
            "document_id": document["id"], "source_path": source_path,
        }

    def is_enabled(self) -> bool:
        with schema.connect(self.root) as connection:
            return True if connection is None else _enabled(connection)

    def set_enabled(self, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            raise ValueError("enabled 必须为布尔值。")
        if self.is_enabled() == enabled:
            return enabled
        with schema.connect(self.root, write=True) as connection:
            connection.execute(
                "INSERT INTO settings(key,value) VALUES ('enabled',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(enabled),)
            )
        return enabled

    def delete_document(self, document_id: int) -> bool:
        if isinstance(document_id, bool) or not str(document_id).isdecimal():
            return False
        identifier = int(document_id)
        if not 0 < identifier < 2**63 or not self.db_path.exists():
            return False
        with schema.connect(self.root, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            _delete_entries(connection, identifier)
            return connection.execute("DELETE FROM documents WHERE id=?", (identifier,)).rowcount > 0

    def backup(self, output: Path) -> Path:
        return schema.backup(self.root, Path(output))

    def restore(self, source: Path) -> Path:
        return schema.restore(self.root, Path(source))
