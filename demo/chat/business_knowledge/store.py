"""Project-owned offline knowledge with per-document atomic revision updates."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path, PurePosixPath, PureWindowsPath
import sqlite3
import tempfile
from typing import Optional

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
