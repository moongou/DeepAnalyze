"""表描述的账户级存储：文档、表描述（带版本）、出处、手动关联、整理任务与检索。

只做数据存取：不解析文档、不调用模型、不认识数据源（自动关联由调用方按严格规则计算）。
人工保存的内容一律记为“已确认”；模型整理的结果只补空缺，不覆盖已确认的内容。
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Mapping, Optional, Sequence
import uuid

from .extract import (
    DocumentError, MAX_TEXT_CHARS, _split_lines, _squeeze, content_of, merge_tables, normalize_content,
    normalize_name, read_document, search_text,
)

DB_FILENAME = "descriptions.sqlite3"
MAX_QUERY_CHARS = 200
STATUSES = ("draft", "confirmed")
JOB_ACTIVE = ("queued", "running")

SCHEMA = '''
CREATE TABLE IF NOT EXISTS documents(
 id TEXT PRIMARY KEY, filename TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 extension TEXT NOT NULL, status TEXT NOT NULL, chars INTEGER NOT NULL, segments TEXT NOT NULL,
 tables INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '[]', dropped TEXT NOT NULL DEFAULT '{}',
 error TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS documents_sha ON documents(sha256);
CREATE TABLE IF NOT EXISTS tables(
 id TEXT PRIMARY KEY, name TEXT NOT NULL, norm TEXT NOT NULL UNIQUE, content TEXT NOT NULL,
 status TEXT NOT NULL, origin TEXT NOT NULL, version INTEGER NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence(
 id INTEGER PRIMARY KEY, table_id TEXT NOT NULL, document_id TEXT NOT NULL DEFAULT '',
 filename TEXT NOT NULL, anchor TEXT NOT NULL, quote TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS evidence_table ON evidence(table_id);
CREATE INDEX IF NOT EXISTS evidence_document ON evidence(document_id);
CREATE TABLE IF NOT EXISTS versions(
 table_id TEXT NOT NULL, version INTEGER NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL,
 origin TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
 PRIMARY KEY(table_id, version));
CREATE TABLE IF NOT EXISTS bindings(
 table_id TEXT NOT NULL, source_id TEXT NOT NULL, physical TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(table_id, source_id));
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, status TEXT NOT NULL, total INTEGER NOT NULL, done INTEGER NOT NULL,
 current TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',
 heartbeat REAL NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job_documents(
 job_id TEXT NOT NULL, document_id TEXT NOT NULL, filename TEXT NOT NULL, position INTEGER NOT NULL,
 status TEXT NOT NULL, chunks_done INTEGER NOT NULL DEFAULT 0, chunks_total INTEGER NOT NULL DEFAULT 0,
 tables INTEGER NOT NULL DEFAULT 0, dropped TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(job_id, document_id));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def _new_id() -> str:
    return uuid.uuid4().hex


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _loads(value: Any, default: Any) -> Any:
    try:
        return json.loads(value) if isinstance(value, str) and value else default
    except ValueError:
        return default


def _match_rank(row: sqlite3.Row, wanted: str, query: str) -> int:
    """检索词与这条描述的贴切程度，越小越靠前。"""
    if wanted and row["norm"] == wanted:
        return 0
    if wanted and row["norm"].startswith(wanted):
        return 1
    content = _loads(row["content"], {})
    labels = [content.get("business_name"), *(content.get("aliases") or [])]
    folded = query.casefold()
    if any(isinstance(label, str) and folded in label.casefold() for label in labels):
        return 2
    return 3


def _safe_segment(source_id: Any, physical: Any) -> tuple[str, str]:
    source = str(source_id or "").strip()
    name = str(physical or "").strip().strip("`\"[] ")
    if not source or not name or len(source) > 256 or len(name) > 256 or any(ord(char) < 32 for char in source + name):
        raise ValueError("数据源或物理表名无效。")
    return source, name


class DescriptionStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / DB_FILENAME

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise ValueError("表描述数据库不能为符号链接。")
        with closing(sqlite3.connect(self.path, timeout=30)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            fts = True
            try:
                connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(search_text, tokenize='trigram')")
            except sqlite3.OperationalError:
                fts = False  # 旧版离线 SQLite 没有分词器时退回子串检索
            with connection:
                yield connection, fts

    # ---- 设置 ----

    def _setting(self, key: str, default: bool) -> bool:
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return default if row is None else row["value"] == "1"

    def _set_setting(self, key: str, value: bool) -> None:
        with self._connect() as (connection, _fts):
            connection.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, "1" if value else "0"))

    def enabled(self) -> bool:
        return self._setting("enabled", True)

    def set_enabled(self, value: bool) -> None:
        self._set_setting("enabled", bool(value))

    def confirmed_only(self) -> bool:
        return self._setting("confirmed_only", False)

    def set_confirmed_only(self, value: bool) -> None:
        self._set_setting("confirmed_only", bool(value))

    def stamp(self) -> Optional[tuple]:
        """数据库文件的时间与大小，变了就说明表描述更新过。"""
        marks = []
        for path in (self.path, self.path.with_name(self.path.name + "-wal")):
            try:
                stat = path.stat()
            except OSError:
                continue
            marks.append((path.name, stat.st_mtime_ns, stat.st_size))
        return tuple(marks) or None

    # ---- 文档 ----

    def import_document(self, filename: Any, data: bytes) -> dict[str, Any]:
        """读取并保存一份资料；内容相同的文件只保留一份。"""
        segments = read_document(filename, data)
        digest = hashlib.sha256(data).hexdigest()
        name = str(filename or "")
        if len(name) > 240 or any(ord(char) < 32 for char in name) or "/" in name or "\\" in name or Path(name).name != name:
            raise DocumentError("文件名不合法。")
        chars = sum(len(segment["text"]) for segment in segments)
        if chars > MAX_TEXT_CHARS:
            raise DocumentError("文件文字超过 12 万字符，请按主题拆分后上传；不会截断。")
        extension = Path(name).suffix.lower()
        folder = self.root / "sources"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (digest + extension)
        if target.is_symlink():
            raise DocumentError("资料存储路径不合法。")
        if not target.is_file():
            temporary = target.with_name(".upload-" + _new_id())
            temporary.write_bytes(data)
            temporary.replace(target)
        existing = self.document_by_sha(digest)
        if existing:
            return {**self._document_out(existing), "duplicate": True}
        document_id = _new_id()
        now = _now()
        with self._connect() as (connection, _fts):
            connection.execute(
                "INSERT INTO documents(id,filename,sha256,size,extension,status,chars,segments,created_at,updated_at) "
                "VALUES (?,?,?,?,?,'ready',?,?,?,?)",
                (document_id, name, digest, len(data), extension, chars, _dumps(segments), now, now),
            )
        row = self._document(connection=None, document_id=document_id)
        return {**self._document_out(row), "duplicate": False}

    @staticmethod
    def _document_out(row: Optional[sqlite3.Row]) -> dict[str, Any]:
        if row is None:
            return {}
        return {
            "id": row["id"], "filename": row["filename"], "sha256": row["sha256"], "size": row["size"],
            "status": row["status"], "chars": row["chars"], "segments": len(_loads(row["segments"], []) or []),
            "tables": row["tables"], "notes": _loads(row["notes"], []), "dropped": _loads(row["dropped"], {}),
            "error": row["error"], "model": row["model"], "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _document(self, connection: Any, document_id: str) -> Optional[sqlite3.Row]:
        if connection is None:
            with self._connect() as (owned, _fts):
                return owned.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        return connection.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()

    def document_by_sha(self, digest: str) -> Optional[sqlite3.Row]:
        with self._connect() as (connection, _fts):
            return connection.execute("SELECT * FROM documents WHERE sha256=?", (digest,)).fetchone()

    def document(self, document_id: str) -> Optional[dict[str, Any]]:
        return self._document_out(self._document(None, str(document_id or ""))) or None

    def documents(self) -> list[dict[str, Any]]:
        with self._connect() as (connection, _fts):
            rows = connection.execute("SELECT * FROM documents ORDER BY created_at DESC, filename LIMIT 500").fetchall()
        return [self._document_out(row) for row in rows]

    def delete_document(self, document_id: str) -> bool:
        """删除原件与分段；出处保留文件名与引文，只是不能再对照原文。"""
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT sha256, extension FROM documents WHERE id=?", (document_id,)).fetchone()
            if row is None:
                return False
            connection.execute("UPDATE evidence SET document_id='' WHERE document_id=?", (document_id,))
            connection.execute("DELETE FROM documents WHERE id=?", (document_id,))
            referenced = connection.execute("SELECT 1 FROM documents WHERE sha256=? LIMIT 1", (row["sha256"],)).fetchone()
        target = self.root / "sources" / (row["sha256"] + row["extension"])
        if referenced is None and target.is_file() and not target.is_symlink():
            target.unlink()
        return True

    def document_segments(self, document_id: str) -> list[dict[str, str]]:
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT segments FROM documents WHERE id=?", (document_id,)).fetchone()
        if row is None:
            return []
        return [dict(segment) for segment in _loads(row["segments"], []) or [] if isinstance(segment, Mapping)]

    def segment_text(self, document_id: str, anchor: str) -> str:
        """出处对应的原文行；找不到时返回空串。"""
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT segments FROM documents WHERE id=?", (document_id,)).fetchone()
        if row is None:
            return ""
        base = str(anchor or "").split("#")[0]
        for segment in _loads(row["segments"], []) or []:
            if segment.get("anchor") != base:
                continue
            for piece_anchor, line in _split_lines(base, str(segment.get("text") or "")):
                if piece_anchor == anchor:
                    return line
            return str(segment.get("text") or "")[:600]
        return ""

    def apply_organized(
        self, document: Mapping[str, Any], tables: Sequence[Mapping[str, Any]], notes: Sequence[str],
        dropped: Mapping[str, int], model: str,
    ) -> dict[str, int]:
        """把一份资料的整理结果并入表描述：新表建草稿，草稿只补空缺，已确认的不动。"""
        counts = {"created": 0, "updated": 0, "skipped_confirmed": 0}
        now = _now()
        filename = str(document.get("filename") or "")
        document_id = str(document.get("id") or "")
        with self._connect() as (connection, fts):
            connection.execute("BEGIN IMMEDIATE")
            for item in tables:
                existing = connection.execute("SELECT * FROM tables WHERE norm=?", (item["norm"],)).fetchone()
                evidence = [
                    {"anchor": str(piece.get("anchor") or ""), "quote": str(piece.get("quote") or "")[:300]}
                    for piece in item.get("evidence") or () if piece.get("anchor")
                ][:12]
                if existing is not None and existing["status"] == "confirmed":
                    counts["skipped_confirmed"] += 1
                    continue
                if existing is None:
                    table_id = _new_id()
                    stored = content_of(normalize_content(content_of(item)))
                    connection.execute(
                        "INSERT INTO tables(id,name,norm,content,status,origin,version,created_at,updated_at) "
                        "VALUES (?,?,?,?,'draft','model',1,?,?)",
                        (table_id, stored["name"], item["norm"], _dumps(stored), now, now),
                    )
                    connection.execute(
                        "INSERT INTO versions VALUES (?,?,?, 'draft','model','',?)",
                        (table_id, 1, _dumps(stored), now),
                    )
                    counts["created"] += 1
                    self._reindex(connection, fts, table_id)
                else:
                    table_id = existing["id"]
                    # 存着的内容不带归一化名字，先补齐再合并；合并只补空缺。
                    current = {**normalize_content(_loads(existing["content"], {})), "evidence": []}
                    merged = merge_tables({existing["norm"]: current}, [item])[existing["norm"]]
                    stored = content_of(merged)
                    if stored != _loads(existing["content"], {}):
                        version = int(existing["version"]) + 1
                        connection.execute(
                            "UPDATE tables SET name=?,content=?,version=?,updated_at=? WHERE id=?",
                            (stored["name"], _dumps(stored), version, now, table_id),
                        )
                        connection.execute(
                            "INSERT INTO versions VALUES (?,?,?,?,'model','整理结果并入',?)",
                            (table_id, version, _dumps(stored), existing["status"], now),
                        )
                        counts["updated"] += 1
                    self._reindex(connection, fts, table_id)
                for piece in evidence:  # 同一份资料的同一条引文不重复记
                    if connection.execute(
                        "SELECT 1 FROM evidence WHERE table_id=? AND document_id=? AND anchor=? AND quote=?",
                        (table_id, document_id, piece["anchor"], piece["quote"]),
                    ).fetchone() is None:
                        connection.execute(
                            "INSERT INTO evidence(table_id,document_id,filename,anchor,quote) VALUES (?,?,?,?,?)",
                            (table_id, document_id, filename, piece["anchor"], piece["quote"]),
                        )
                self._reindex(connection, fts, table_id)
            connection.execute(
                "UPDATE documents SET status='organized',tables=?,notes=?,dropped=?,error='',model=?,updated_at=? WHERE id=?",
                (len(tables), _dumps(list(notes)[:20]), _dumps(dict(dropped)), model, now, document_id),
            )
        return counts

    def mark_failed(self, document_id: str, error: str) -> None:
        with self._connect() as (connection, _fts):
            connection.execute(
                "UPDATE documents SET status=CASE WHEN tables>0 THEN 'organized' ELSE 'failed' END,error=?,updated_at=? WHERE id=?",
                (str(error)[:500], _now(), document_id),
            )

    # ---- 检索索引 ----

    def _reindex(self, connection: Any, fts: bool, table_id: str) -> None:
        if not fts:
            return
        row = connection.execute("SELECT rowid, content FROM tables WHERE id=?", (table_id,)).fetchone()
        connection.execute("DELETE FROM search_fts WHERE rowid=?", (row["rowid"],))
        connection.execute("INSERT INTO search_fts(rowid,search_text) VALUES (?,?)", (row["rowid"], search_text(_loads(row["content"], {}))))

    def _where(self, connection: Any, fts: bool, query: str, status: str) -> tuple[str, list[Any]]:
        clauses, params = [], []
        if status in STATUSES:
            clauses.append("t.status=?")
            params.append(status)
        if query:
            pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            columns = "t.name||char(10)||t.content"
            clauses.append(columns + " LIKE ? ESCAPE '\\'")
            params.append(pattern)
            if len(query) >= 3 and fts:
                # FTS 只用来缩小候选，最终仍以 LIKE 的子串语义为准。
                clauses.append("t.rowid IN (SELECT rowid FROM search_fts WHERE search_fts MATCH ?)")
                params.append('"' + query.replace('"', '""') + '"')
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    # ---- 表描述 ----

    @staticmethod
    def _table_out(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"], "name": row["name"], "norm": row["norm"], "status": row["status"], "origin": row["origin"],
            "version": row["version"], "created_at": row["created_at"], "updated_at": row["updated_at"],
            **_loads(row["content"], {}),
        }

    def list_tables(self, query: str = "", status: str = "", offset: int = 0, limit: int = 50) -> dict[str, Any]:
        return self._list_tables(query, status, offset, max(1, min(int(limit), 500)))

    def _list_tables(self, query: str, status: str, offset: int, limit: int) -> dict[str, Any]:
        """按子串检索并分页；关联状态由调用方按数据源计算，所以这里可以一次取全。"""
        query = str(query or "").strip()[:MAX_QUERY_CHARS]
        offset, limit = max(0, int(offset)), max(1, int(limit))
        with self._connect() as (connection, fts):
            where, params = self._where(connection, fts, query, status)
            total = connection.execute("SELECT count(*) FROM tables t" + where, params).fetchone()[0]
            if query:
                # 带检索词时按贴切程度排：表名完全相同 → 表名开头相同 → 业务名或别名里出现 → 只在正文里提到。
                # 业务名和别名在 content 里，所以在 Python 里排，不依赖 SQLite 的 JSON 函数。
                rows = connection.execute("SELECT t.* FROM tables t" + where, params).fetchall()
                wanted = normalize_name(query)
                ranks = {row["id"]: _match_rank(row, wanted, query) for row in rows}
                rows.sort(key=lambda row: row["name"])
                rows.sort(key=lambda row: row["updated_at"], reverse=True)
                rows.sort(key=lambda row: (ranks[row["id"]], 0 if row["status"] == "draft" else 1))
                rows = rows[offset:offset + limit]
            else:
                rows = connection.execute(
                    "SELECT t.* FROM tables t" + where + " ORDER BY t.status DESC, t.updated_at DESC, t.name LIMIT ? OFFSET ?",
                    (*params, limit, offset),
                ).fetchall()
            items = []
            for row in rows:
                counts = connection.execute(
                    "SELECT count(*), count(DISTINCT document_id) FROM evidence WHERE table_id=? AND document_id<>''",
                    (row["id"],),
                ).fetchone()
                bindings = [
                    {"source_id": item["source_id"], "physical": item["physical"]}
                    for item in connection.execute("SELECT source_id, physical FROM bindings WHERE table_id=?", (row["id"],))
                ]
                items.append({**self._table_out(row), "evidence_count": counts[0], "document_count": counts[1], "bindings": bindings})
        return {"total": total, "items": items, "offset": offset, "limit": limit}

    def all_tables(self) -> list[dict[str, Any]]:
        """分析时用的全量清单（不含出处原文）。"""
        with self._connect() as (connection, _fts):
            rows = connection.execute("SELECT * FROM tables ORDER BY name").fetchall()
            bindings: dict[str, list[dict[str, str]]] = {}
            for row in connection.execute("SELECT table_id, source_id, physical FROM bindings"):
                bindings.setdefault(row["table_id"], []).append({"source_id": row["source_id"], "physical": row["physical"]})
        return [{**self._table_out(row), "bindings": bindings.get(row["id"], [])} for row in rows]

    def get_table(self, table_id: str, with_versions: bool = True) -> Optional[dict[str, Any]]:
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT * FROM tables WHERE id=?", (table_id,)).fetchone()
            if row is None:
                return None
            content = _loads(row["content"], {})
            evidence = []
            for item in connection.execute(
                "SELECT document_id, filename, anchor, quote FROM evidence WHERE table_id=? ORDER BY id", (table_id,)
            ):
                evidence.append({
                    "document_id": item["document_id"], "filename": item["filename"], "anchor": item["anchor"],
                    "quote": item["quote"], "context": self._context(connection, item),
                })
            bindings = [
                {"source_id": item["source_id"], "physical": item["physical"]}
                for item in connection.execute("SELECT source_id, physical FROM bindings WHERE table_id=?", (table_id,))
            ]
            versions = [
                {"version": item["version"], "status": item["status"], "origin": item["origin"], "note": item["note"],
                 "created_at": item["created_at"], "content": _loads(item["content"], {})}
                for item in connection.execute(
                    "SELECT version,status,origin,note,created_at,content FROM versions WHERE table_id=? ORDER BY version DESC",
                    (table_id,),
                )
            ] if with_versions else []
        return {
            **self._table_out(row), "content": content, "evidence": evidence, "bindings": bindings, "versions": versions,
            "evidence_count": sum(1 for item in evidence if item["document_id"]),
            "document_count": len({item["document_id"] for item in evidence if item["document_id"]}),
        }

    def _context(self, connection: Any, item: sqlite3.Row) -> str:
        if not item["document_id"]:
            return ""
        row = connection.execute("SELECT segments FROM documents WHERE id=?", (item["document_id"],)).fetchone()
        if row is None:
            return ""
        base = str(item["anchor"] or "").split("#")[0]
        needle = _squeeze(str(item["quote"] or "")).casefold()[:12]
        for segment in _loads(row["segments"], []) or []:
            if segment.get("anchor") != base:
                continue
            text = str(segment.get("text") or "")
            if not needle or needle in _squeeze(text).casefold():
                head = re.sub(r"\s+", "", str(item["quote"] or ""))[:6]
                index = text.find(head) if head else -1
                start = max(0, index - 200) if index >= 0 else 0
                return text[start:start + 500]
            return text[:500]
        return ""

    def create_table(self, content: Mapping[str, Any]) -> dict[str, Any]:
        """手工新建：人写的内容，直接记为已确认。"""
        cleaned = normalize_content(content)
        table_id, now = _new_id(), _now()
        with self._connect() as (connection, fts):
            if connection.execute("SELECT 1 FROM tables WHERE norm=?", (cleaned["norm"],)).fetchone():
                raise ValueError("已经有这张表的描述了。")
            connection.execute(
                "INSERT INTO tables(id,name,norm,content,status,origin,version,created_at,updated_at) "
                "VALUES (?,?,?,?,'confirmed','manual',1,?,?)",
                (table_id, cleaned["name"], cleaned["norm"], _dumps(cleaned), now, now),
            )
            connection.execute(
                "INSERT INTO versions VALUES (?,?,?,'confirmed','manual','手工新建',?)",
                (table_id, 1, _dumps(content_of(cleaned)), now),
            )
            self._reindex(connection, fts, table_id)
        return self.get_table(table_id) or {}

    def update_table(self, table_id: str, content: Mapping[str, Any], note: str = "人工修改") -> dict[str, Any]:
        """人工保存：内容以人改为准，状态记为已确认。"""
        cleaned = normalize_content(content)
        now = _now()
        with self._connect() as (connection, fts):
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM tables WHERE id=?", (table_id,)).fetchone()
            if row is None:
                raise KeyError(table_id)
            clash = connection.execute("SELECT id FROM tables WHERE norm=? AND id<>?", (cleaned["norm"], table_id)).fetchone()
            if clash is not None:
                raise ValueError("已经有一张表的描述用了这个表名。")
            stored = content_of(cleaned)
            version = int(row["version"]) + 1
            connection.execute(
                "UPDATE tables SET name=?,norm=?,content=?,status='confirmed',version=?,updated_at=? WHERE id=?",
                (cleaned["name"], cleaned["norm"], _dumps(stored), version, now, table_id),
            )
            connection.execute(
                "INSERT INTO versions VALUES (?,?,?,'confirmed','manual',?,?)",
                (table_id, version, _dumps(stored), str(note or "")[:200], now),
            )
            self._reindex(connection, fts, table_id)
        return self.get_table(table_id) or {}

    def set_status(self, table_id: str, status: str) -> dict[str, Any]:
        if status not in STATUSES:
            raise ValueError("状态无效。")
        now = _now()
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT * FROM tables WHERE id=?", (table_id,)).fetchone()
            if row is None:
                raise KeyError(table_id)
            if row["status"] != status:
                version = int(row["version"]) + 1
                connection.execute("UPDATE tables SET status=?,version=?,updated_at=? WHERE id=?", (status, version, now, table_id))
                connection.execute(
                    "INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
                    (table_id, version, row["content"], status, row["origin"],
                     "人工确认" if status == "confirmed" else "撤销确认", now),
                )
        return self.get_table(table_id) or {}

    def restore(self, table_id: str, version: int) -> dict[str, Any]:
        now = _now()
        with self._connect() as (connection, fts):
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM tables WHERE id=?", (table_id,)).fetchone()
            if row is None:
                raise KeyError(table_id)
            old = connection.execute("SELECT content FROM versions WHERE table_id=? AND version=?", (table_id, int(version))).fetchone()
            if old is None:
                raise KeyError(version)
            cleaned = normalize_content(_loads(old["content"], {}))
            clash = connection.execute("SELECT id FROM tables WHERE norm=? AND id<>?", (cleaned["norm"], table_id)).fetchone()
            if clash is not None:
                raise ValueError("那一版的表名现在被另一张表的描述占用了，不能恢复。")
            number = int(row["version"]) + 1
            connection.execute(
                "UPDATE tables SET name=?,norm=?,content=?,version=?,updated_at=? WHERE id=?",
                (cleaned["name"], cleaned["norm"], _dumps(content_of(cleaned)), number, now, table_id),
            )
            connection.execute(
                "INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
                (table_id, number, _dumps(content_of(cleaned)), row["status"], "manual", f"恢复自第 {int(version)} 版", now),
            )
            self._reindex(connection, fts, table_id)
        return self.get_table(table_id) or {}

    def delete_table(self, table_id: str) -> bool:
        with self._connect() as (connection, fts):
            row = connection.execute("SELECT rowid FROM tables WHERE id=?", (table_id,)).fetchone()
            if row is None:
                return False
            connection.execute("DELETE FROM evidence WHERE table_id=?", (table_id,))
            connection.execute("DELETE FROM versions WHERE table_id=?", (table_id,))
            connection.execute("DELETE FROM bindings WHERE table_id=?", (table_id,))
            if fts:
                connection.execute("DELETE FROM search_fts WHERE rowid=?", (row["rowid"],))
            connection.execute("DELETE FROM tables WHERE id=?", (table_id,))
        return True

    def link(self, table_id: str, source_id: Any, physical: Any) -> list[dict[str, str]]:
        """手动关联：表描述里的名字与物理表对不上时，由人来指定。"""
        source, name = _safe_segment(source_id, physical)
        with self._connect() as (connection, _fts):
            if connection.execute("SELECT 1 FROM tables WHERE id=?", (table_id,)).fetchone() is None:
                raise KeyError(table_id)
            connection.execute(
                "INSERT OR REPLACE INTO bindings VALUES (?,?,?,?)", (table_id, source, name, _now()),
            )
        return self.get_table(table_id, with_versions=False)["bindings"]

    def unlink(self, table_id: str, source_id: Any) -> list[dict[str, str]]:
        with self._connect() as (connection, _fts):
            connection.execute("DELETE FROM bindings WHERE table_id=? AND source_id=?", (table_id, str(source_id or "")))
        return self.get_table(table_id, with_versions=False)["bindings"]

    # ---- 整理任务 ----

    def create_job(self, document_ids: Sequence[str], model: str) -> dict[str, Any]:
        job_id, now = _new_id(), _now()
        wanted = list(dict.fromkeys(str(item) for item in document_ids if item))[:20]
        if not wanted:
            raise ValueError("请选择要整理的资料。")
        with self._connect() as (connection, _fts):
            connection.execute("BEGIN IMMEDIATE")
            documents = []
            for position, document_id in enumerate(wanted, 1):
                row = connection.execute("SELECT id, filename FROM documents WHERE id=?", (document_id,)).fetchone()
                if row is None:
                    raise KeyError(document_id)
                documents.append((job_id, row["id"], row["filename"], position))
            connection.execute(
                "INSERT INTO jobs(id,status,total,done,heartbeat,created_at,updated_at) VALUES (?,?,?,0,?,?,?)",
                (job_id, "queued", len(documents), time.time(), now, now),
            )
            connection.executemany(
                "INSERT INTO job_documents(job_id,document_id,filename,position,status) VALUES (?,?,?,?,'pending')",
                documents,
            )
        return self.job(job_id) or {}

    def active_job(self, max_age_seconds: float = 600.0) -> Optional[dict[str, Any]]:
        """仍在跑的任务；心跳过久的按“中断”处理并改掉状态，免得账户一直被占着。"""
        with self._connect() as (connection, fts):
            connection.execute("BEGIN IMMEDIATE")
            for row in connection.execute("SELECT id, heartbeat FROM jobs WHERE status IN ('queued','running')").fetchall():
                if time.time() - float(row["heartbeat"]) > max_age_seconds:
                    connection.execute(
                        "UPDATE jobs SET status='failed',error=?,updated_at=? WHERE id=?",
                        ("服务重启或长时间无响应，整理中断；未完成的资料可以重新整理。", _now(), row["id"]),
                    )
                    connection.execute(
                        "UPDATE job_documents SET status='pending',error='' WHERE job_id=? AND status='running'",
                        (row["id"],),
                    )
            fresh = connection.execute(
                "SELECT id FROM jobs WHERE status IN ('queued','running') ORDER BY created_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return self.job(fresh["id"]) if fresh else None

    def job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                return None
            documents = [
                {
                    "document_id": item["document_id"], "filename": item["filename"], "status": item["status"],
                    "chunks_done": item["chunks_done"], "chunks_total": item["chunks_total"], "tables": item["tables"],
                    "dropped": _loads(item["dropped"], {}), "error": item["error"],
                }
                for item in connection.execute(
                    "SELECT * FROM job_documents WHERE job_id=? ORDER BY position", (job_id,)
                )
            ]
        return {
            "id": row["id"], "status": row["status"], "total": row["total"], "done": row["done"],
            "current": row["current"], "error": row["error"], "model": row["model"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "documents": documents,
        }

    def latest_job(self) -> Optional[dict[str, Any]]:
        with self._connect() as (connection, _fts):
            row = connection.execute("SELECT id FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
        return self.job(row["id"]) if row else None

    def update_job(self, job_id: str, **fields: Any) -> None:
        allowed = {"status", "done", "current", "error", "model"}
        payload = {key: value for key, value in fields.items() if key in allowed}
        if not payload:
            return
        assignments = ",".join(f"{key}=?" for key in payload)
        with self._connect() as (connection, _fts):
            connection.execute(
                f"UPDATE jobs SET {assignments},heartbeat=?,updated_at=? WHERE id=?",
                (*payload.values(), time.time(), _now(), job_id),
            )

    def update_job_document(self, job_id: str, document_id: str, **fields: Any) -> None:
        allowed = {"status", "chunks_done", "chunks_total", "tables", "dropped", "error"}
        payload = {key: (_dumps(value) if key == "dropped" else value) for key, value in fields.items() if key in allowed}
        if not payload:
            return
        assignments = ",".join(f"{key}=?" for key in payload)
        with self._connect() as (connection, _fts):
            connection.execute(
                f"UPDATE job_documents SET {assignments} WHERE job_id=? AND document_id=?",
                (*payload.values(), job_id, document_id),
            )

    # ---- 统计、导出与导入 ----

    def stats(self) -> dict[str, Any]:
        with self._connect() as (connection, fts):
            documents = {
                status: connection.execute("SELECT count(*) FROM documents WHERE status=?", (status,)).fetchone()[0]
                for status in ("ready", "organized", "failed")
            }
            tables = {
                status: connection.execute("SELECT count(*) FROM tables WHERE status=?", (status,)).fetchone()[0]
                for status in STATUSES
            }
            fields = sum(
                len(_loads(row["content"], {}).get("fields") or []) for row in connection.execute("SELECT content FROM tables")
            )
        return {
            "documents": documents, "tables": tables, "fields": fields, "enabled": self.enabled(),
            "confirmed_only": self.confirmed_only(), "full_text_search": fts,
        }

    def export(self) -> dict[str, Any]:
        with self._connect() as (connection, _fts):
            tables = []
            for row in connection.execute("SELECT * FROM tables ORDER BY name"):
                tables.append({
                    "name": row["name"], "status": row["status"], "origin": row["origin"], "version": row["version"],
                    "created_at": row["created_at"], "updated_at": row["updated_at"], "content": _loads(row["content"], {}),
                    "evidence": [
                        {"filename": item["filename"], "anchor": item["anchor"], "quote": item["quote"]}
                        for item in connection.execute(
                            "SELECT filename, anchor, quote FROM evidence WHERE table_id=? ORDER BY id", (row["id"],)
                        )
                    ],
                    "bindings": [
                        {"source_id": item["source_id"], "physical": item["physical"]}
                        for item in connection.execute(
                            "SELECT source_id, physical FROM bindings WHERE table_id=?", (row["id"],)
                        )
                    ],
                })
        return {"format": "deepanalyze-table-descriptions", "version": 1, "exported_at": _now(), "tables": tables}

    def restore_export(self, payload: Mapping[str, Any]) -> dict[str, int]:
        """导入另一份导出：新表照建；已有的表只在导出版本更新时替换；出处保留文件名与引文。"""
        if not isinstance(payload, Mapping) or payload.get("format") != "deepanalyze-table-descriptions" \
                or not isinstance(payload.get("tables"), list):
            raise ValueError("这不是表描述的导出文件。")
        counts = {"created": 0, "updated": 0, "skipped": 0}
        now = _now()
        with self._connect() as (connection, fts):
            connection.execute("BEGIN IMMEDIATE")
            for item in payload["tables"][:5000]:
                if not isinstance(item, Mapping) or not isinstance(item.get("content"), Mapping):
                    raise ValueError("导出文件里有无效的表描述。")
                cleaned = normalize_content(item["content"])
                content = content_of(cleaned)
                row = connection.execute("SELECT * FROM tables WHERE norm=?", (cleaned["norm"],)).fetchone()
                if row is not None and int(item.get("version") or 0) <= int(row["version"]):
                    counts["skipped"] += 1
                    continue
                status = item.get("status") if item.get("status") in STATUSES else "confirmed"
                origin = item.get("origin") if item.get("origin") in ("model", "manual") else "manual"
                if row is None:
                    table_id, number = _new_id(), max(1, int(item.get("version") or 1))
                    connection.execute(
                        "INSERT INTO tables(id,name,norm,content,status,origin,version,created_at,updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (table_id, cleaned["name"], cleaned["norm"], _dumps(content), status, origin, number, now, now),
                    )
                    connection.execute(
                        "INSERT INTO versions VALUES (?,?,?,?,?,?,?)", (table_id, number, _dumps(content), status, origin, "导入", now),
                    )
                    counts["created"] += 1
                else:
                    table_id = row["id"]
                    version = int(row["version"]) + 1
                    connection.execute(
                        "UPDATE tables SET name=?,norm=?,content=?,status=?,version=?,updated_at=? WHERE id=?",
                        (cleaned["name"], cleaned["norm"], _dumps(content), status, version, now, table_id),
                    )
                    connection.execute(
                        "INSERT INTO versions VALUES (?,?,?,?,?,'导入较新的版本',?)",
                        (table_id, version, _dumps(content), status, origin, now),
                    )
                    counts["updated"] += 1
                for piece in (item.get("evidence") or [])[:40]:
                    if isinstance(piece, Mapping) and piece.get("quote"):
                        connection.execute(
                            "INSERT INTO evidence(table_id,document_id,filename,anchor,quote) VALUES (?, '',?,?,?)",
                            (table_id, str(piece.get("filename") or "")[:240], str(piece.get("anchor") or "")[:80],
                             str(piece.get("quote") or "")[:300]),
                        )
                for piece in (item.get("bindings") or [])[:20]:
                    if isinstance(piece, Mapping):
                        try:
                            source, name = _safe_segment(piece.get("source_id"), piece.get("physical"))
                        except ValueError:
                            continue
                        connection.execute(
                            "INSERT OR REPLACE INTO bindings VALUES (?,?,?,?)", (table_id, source, name, now),
                        )
                self._reindex(connection, fts, table_id)
        return counts
