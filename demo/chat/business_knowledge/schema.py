"""SQLite lifecycle and safe, standalone copies of extracted business knowledge."""

from contextlib import closing, contextmanager
from functools import lru_cache
import gzip
import os
from pathlib import Path, PurePosixPath
import sqlite3
import tempfile
from typing import Iterator, Optional


DATABASE_NAME = "knowledge.sqlite3"
APPLICATION_ID = 0x44414B42
SCHEMA_VERSION = 1
BUSY_TIMEOUT_MS = 3000
COMPRESSED_BACKUP_SUFFIX = ".gz"
BACKUP_COPY_CHUNK_BYTES = 1024 * 1024
MAX_BACKUP_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    namespace TEXT NOT NULL,
    source_path TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    byte_size INTEGER NOT NULL DEFAULT 0,
    parser_version TEXT NOT NULL DEFAULT '',
    detected_format TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('ready', 'failed', 'needs_conversion')),
    entry_count INTEGER NOT NULL DEFAULT 0 CHECK(entry_count >= 0),
    warnings TEXT NOT NULL DEFAULT '[]',
    error TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0),
    last_attempt_sha256 TEXT NOT NULL DEFAULT '',
    UNIQUE(namespace, source_path)
);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    table_name TEXT NOT NULL,
    field_name TEXT NOT NULL,
    data_type TEXT NOT NULL,
    description TEXT NOT NULL,
    code_values TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    row_number INTEGER NOT NULL CHECK(row_number >= 0),
    confidence TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS entries_document ON entries(document_id);
CREATE INDEX IF NOT EXISTS entries_kind ON entries(kind);
CREATE INDEX IF NOT EXISTS entries_table ON entries(table_name, document_id);
CREATE INDEX IF NOT EXISTS documents_filters ON documents(namespace, status);
CREATE INDEX IF NOT EXISTS documents_updated ON documents(updated_at DESC, id DESC);
CREATE VIRTUAL TABLE IF NOT EXISTS entry_fts USING fts5(
    title_terms, identifier_terms, text_terms,
    tokenize="unicode61 tokenchars '_'"
);
"""
DOCUMENT_FIELDS = (
    "namespace", "source_path", "filename", "sha256", "byte_size", "parser_version",
    "detected_format", "status", "entry_count", "warnings", "error", "updated_at",
    "revision", "last_attempt_sha256",
)
ENTRY_FIELDS = (
    "kind", "title", "text", "table_name", "field_name", "data_type", "description",
    "code_values", "sheet_name", "row_number", "confidence",
)


@lru_cache(maxsize=1)
def fts_available() -> bool:
    with closing(sqlite3.connect(":memory:")) as connection:
        try:
            connection.execute("CREATE VIRTUAL TABLE probe USING fts5(value)")
            return True
        except sqlite3.OperationalError:
            return False


def _initialize(connection: sqlite3.Connection) -> None:
    if not fts_available():
        raise RuntimeError("SQLite 缺少 FTS5，请安装支持 FTS5 的离线运行环境。")
    existing = connection.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]
    if existing:
        _check_identity(connection)
        return
    connection.executescript(
        "BEGIN IMMEDIATE;\n" + SCHEMA_SQL
        + f"\nPRAGMA application_id = {APPLICATION_ID};"
        + f"\nPRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;"
    )


def _check_identity(connection: sqlite3.Connection) -> None:
    identity = connection.execute("PRAGMA application_id").fetchone()[0]
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if identity != APPLICATION_ID or version != SCHEMA_VERSION:
        raise ValueError("不是受支持的业务知识库文件，或知识库版本不兼容。")


@contextmanager
def connect(root: Path, write: bool = False) -> Iterator[Optional[sqlite3.Connection]]:
    path = Path(root) / DATABASE_NAME
    if not write and not path.exists():
        yield None
        return
    if path.is_symlink():
        raise ValueError("知识库文件不能是符号链接。")
    if write:
        Path(root).mkdir(parents=True, exist_ok=True)
    uri = path.resolve().as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_MS / 1000)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA trusted_schema = OFF")
        if write:
            _initialize(connection)
            connection.execute("PRAGMA journal_mode = WAL")
        else:
            connection.execute("BEGIN")
            if connection.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0:
                yield None
                return
            _check_identity(connection)
        with connection:
            yield connection


def _schema_description(connection: sqlite3.Connection) -> tuple:
    rows = connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master "
        "WHERE sql IS NOT NULL ORDER BY type, name"
    ).fetchall()
    return tuple(tuple(row) for row in rows)


@lru_cache(maxsize=1)
def _expected_schema() -> tuple:
    with closing(sqlite3.connect(":memory:")) as connection:
        _initialize(connection)
        return _schema_description(connection)


def validate_backup(connection: sqlite3.Connection) -> None:
    """Reject arbitrary databases, added triggers/views and corrupted backups."""
    _check_identity(connection)
    if _schema_description(connection) != _expected_schema():
        raise ValueError("知识库结构校验失败；不接受包含额外表、视图或触发器的文件。")
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("知识库完整性检查失败，请重新导出备份。")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("知识库关联数据不完整，请重新导出备份。")


def _copy_connection(source: sqlite3.Connection, output: Path) -> Path:
    """Publish a complete copy atomically without overwriting any existing path."""
    if output.exists() or output.is_symlink():
        raise FileExistsError("目标文件已存在，请选择一个新的备份文件名。")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, staging_name = tempfile.mkstemp(prefix=".knowledge-backup-", dir=output.parent)
    os.close(descriptor)
    staging = Path(staging_name)
    try:
        with closing(sqlite3.connect(staging)) as destination:
            source.backup(destination, pages=256, sleep=0.05)
            destination.execute("PRAGMA journal_mode = DELETE")
            validate_backup(destination)
        with staging.open("rb") as handle:
            os.fsync(handle.fileno())
        os.link(staging, output)
        return output
    finally:
        staging.unlink(missing_ok=True)


def _gzip_backup(source: Path, output: Path) -> Path:
    """Compress a verified SQLite snapshot without retaining a second full copy."""
    if output.exists() or output.is_symlink():
        raise FileExistsError("目标文件已存在，请选择一个新的备份文件名。")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, staging_name = tempfile.mkstemp(prefix=".knowledge-backup-", dir=output.parent)
    os.close(descriptor)
    staging = Path(staging_name)
    try:
        with source.open("rb") as input_stream, gzip.open(staging, "wb", compresslevel=9) as output_stream:
            while chunk := input_stream.read(BACKUP_COPY_CHUNK_BYTES):
                output_stream.write(chunk)
        with staging.open("rb") as handle:
            os.fsync(handle.fileno())
        os.link(staging, output)
        return output
    finally:
        staging.unlink(missing_ok=True)


def _compressed_backup(source: sqlite3.Connection, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="deepanalyze-knowledge-backup-", dir=output.parent) as directory:
        snapshot = Path(directory) / DATABASE_NAME
        _copy_connection(source, snapshot)
        return _gzip_backup(snapshot, output)


def backup(root: Path, output: Path) -> Path:
    """Copy only the SQLite knowledge database, optionally as a gzip archive."""
    output = Path(output)
    with connect(root) as source:
        if source is not None:
            if output.suffix.lower() == COMPRESSED_BACKUP_SUFFIX:
                return _compressed_backup(source, output)
            return _copy_connection(source, output)
    with closing(sqlite3.connect(":memory:")) as empty:
        _initialize(empty)
        if output.suffix.lower() == COMPRESSED_BACKUP_SUFFIX:
            return _compressed_backup(empty, output)
        return _copy_connection(empty, output)


def _entry_values(connection: sqlite3.Connection, document_id: int) -> tuple:
    columns = ", ".join(ENTRY_FIELDS)
    ordering = ", ".join(ENTRY_FIELDS)
    rows = connection.execute(
        "SELECT " + columns + " FROM entries WHERE document_id=? ORDER BY " + ordering,
        (document_id,),
    )
    return tuple(tuple(row[field] for field in ENTRY_FIELDS) for row in rows)


def _same_document(source: sqlite3.Connection, source_row: sqlite3.Row, target: sqlite3.Connection, target_row: sqlite3.Row) -> bool:
    fields = tuple(field for field in DOCUMENT_FIELDS if field not in ("source_path", "filename", "updated_at", "revision"))
    return (
        tuple(source_row[field] for field in fields) == tuple(target_row[field] for field in fields)
        and _entry_values(source, source_row["id"]) == _entry_values(target, target_row["id"])
    )


def _backup_path(source_path: str, digest: str, sequence: int) -> str:
    path = PurePosixPath(source_path)
    parent = "" if str(path.parent) == "." else str(path.parent) + "/"
    suffix = path.suffix
    marker = " [备份-{}{}]".format(digest[:12] or "unknown", "" if sequence == 1 else "-" + str(sequence))
    available = 2048 - len(parent) - len(marker) - len(suffix)
    if available < 1:
        raise ValueError("备份来源路径过长，无法追加还原版本。")
    return parent + path.stem[:available] + marker + suffix


def _append_path(source: sqlite3.Connection, source_row: sqlite3.Row, target: sqlite3.Connection) -> tuple:
    for sequence in range(1, 10001):
        candidate = _backup_path(source_row["source_path"], source_row["sha256"], sequence)
        existing = target.execute(
            "SELECT * FROM documents WHERE namespace=? AND source_path=?",
            (source_row["namespace"], candidate),
        ).fetchone()
        if existing is None or _same_document(source, source_row, target, existing):
            return candidate, existing
    raise ValueError("备份版本过多，无法生成新的安全来源路径。")


def _insert_document(source: sqlite3.Connection, source_row: sqlite3.Row, target: sqlite3.Connection, source_path: str) -> None:
    values = tuple(source_row[field] if field != "source_path" else source_path for field in DOCUMENT_FIELDS)
    columns = ", ".join(DOCUMENT_FIELDS)
    placeholders = ", ".join("?" for _ in DOCUMENT_FIELDS)
    identifier = target.execute("INSERT INTO documents (" + columns + ") VALUES (" + placeholders + ")", values).lastrowid
    entry_columns = ", ".join(("document_id", *ENTRY_FIELDS))
    entry_placeholders = ", ".join("?" for _ in range(len(ENTRY_FIELDS) + 1))
    for entry in source.execute("SELECT " + ", ".join(ENTRY_FIELDS) + " FROM entries WHERE document_id=? ORDER BY id", (source_row["id"],)):
        target.execute(
            "INSERT INTO entries (" + entry_columns + ") VALUES (" + entry_placeholders + ")",
            (identifier, *(entry[field] for field in ENTRY_FIELDS)),
        )


def _rebuild_fts(connection: sqlite3.Connection) -> None:
    from . import search
    connection.execute("DELETE FROM entry_fts")
    for entry in connection.execute("SELECT * FROM entries ORDER BY id"):
        identifiers = " ".join((entry["table_name"], entry["field_name"], entry["code_values"]))
        content = " ".join((entry["text"], entry["description"], entry["data_type"], entry["sheet_name"]))
        connection.execute(
            "INSERT INTO entry_fts(rowid,title_terms,identifier_terms,text_terms) VALUES (?,?,?,?)",
            (entry["id"], search.index_terms(entry["title"]), search.index_terms(identifiers), search.index_terms(content)),
        )


def _is_gzip_backup(source: Path) -> bool:
    with source.open("rb") as handle:
        return handle.read(2) == b"\x1f\x8b"


def _decompress_backup(source: Path, destination: Path) -> None:
    written = 0
    try:
        with gzip.open(source, "rb") as input_stream, destination.open("xb") as output_stream:
            while chunk := input_stream.read(BACKUP_COPY_CHUNK_BYTES):
                written += len(chunk)
                if written > MAX_BACKUP_UNCOMPRESSED_BYTES:
                    raise ValueError("压缩备份展开后超过 2 GiB 限制。")
                output_stream.write(chunk)
    except (gzip.BadGzipFile, EOFError, OSError) as error:
        destination.unlink(missing_ok=True)
        raise ValueError("压缩备份文件损坏或格式不正确。") from error


@contextmanager
def _restore_source(source: Path) -> Iterator[Path]:
    if not _is_gzip_backup(source):
        yield source
        return
    with tempfile.TemporaryDirectory(prefix="deepanalyze-knowledge-restore-") as directory:
        destination = Path(directory) / DATABASE_NAME
        _decompress_backup(source, destination)
        yield destination


def restore(root: Path, source: Path) -> dict:
    """Merge a validated backup: exact sources replace; differing sources are versioned."""
    target = Path(root) / DATABASE_NAME
    source = Path(source)
    if not source.is_file() or source.is_symlink():
        raise ValueError("请选择有效的知识库备份文件，不能使用符号链接。")
    if target.exists() and source.resolve() == target.resolve():
        raise ValueError("不能把当前知识库作为还原备份。")
    try:
        with _restore_source(source) as restored_source, closing(sqlite3.connect(restored_source.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA trusted_schema = OFF")
            validate_backup(connection)
            documents = tuple(connection.execute("SELECT * FROM documents ORDER BY id"))
            with connect(root, write=True) as destination:
                destination.execute("BEGIN IMMEDIATE")
                target_was_empty = destination.execute("SELECT count(*) FROM documents").fetchone()[0] == 0
                summary = {"path": str(target), "overwritten": 0, "appended": 0, "settings_restored": target_was_empty}
                for document in documents:
                    existing = destination.execute(
                        "SELECT * FROM documents WHERE namespace=? AND source_path=?",
                        (document["namespace"], document["source_path"]),
                    ).fetchone()
                    if existing is None:
                        _insert_document(connection, document, destination, document["source_path"])
                        summary["appended"] += 1
                        continue
                    path, matching = (document["source_path"], existing) if _same_document(connection, document, destination, existing) else _append_path(connection, document, destination)
                    if matching is not None:
                        destination.execute("DELETE FROM documents WHERE id=?", (matching["id"],))
                        summary["overwritten"] += 1
                    else:
                        summary["appended"] += 1
                    _insert_document(connection, document, destination, path)
                if target_was_empty:
                    destination.execute("DELETE FROM settings")
                    for setting in connection.execute("SELECT key,value FROM settings"):
                        destination.execute("INSERT INTO settings(key,value) VALUES (?,?)", tuple(setting))
                _rebuild_fts(destination)
                return summary
    except sqlite3.DatabaseError as error:
        raise ValueError("无法读取知识库备份，请检查文件格式与完整性。") from error
