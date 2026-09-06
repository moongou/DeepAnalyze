"""Versioned SQLite schema and safe account scoped connections."""
from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3

APPLICATION_ID = 0x44414153
SCHEMA_VERSION = 1
SCHEMA = '''
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, prompt TEXT NOT NULL, source_ids TEXT NOT NULL,
 idempotency_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'draft',
 spec_version INTEGER NOT NULL DEFAULT 0, review TEXT, report_markdown TEXT NOT NULL DEFAULT '',
 error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS specs (
 run_id TEXT NOT NULL REFERENCES runs(id), version INTEGER NOT NULL, payload TEXT NOT NULL,
 created_at TEXT NOT NULL, PRIMARY KEY(run_id, version)
);
CREATE TABLE IF NOT EXISTS steps (
 run_id TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL, payload TEXT NOT NULL,
 status TEXT NOT NULL, result TEXT, error TEXT, spec_version INTEGER NOT NULL,
 PRIMARY KEY(run_id,id)
);
CREATE TABLE IF NOT EXISTS evidence (
 run_id TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL, payload TEXT NOT NULL,
 stale INTEGER NOT NULL DEFAULT 0, spec_version INTEGER NOT NULL, PRIMARY KEY(run_id,id)
);
CREATE TABLE IF NOT EXISTS findings (
 run_id TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL, payload TEXT NOT NULL,
 stale INTEGER NOT NULL DEFAULT 0, spec_version INTEGER NOT NULL, PRIMARY KEY(run_id,id)
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id),
 kind TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), payload TEXT NOT NULL, created_at TEXT NOT NULL
);
'''


def account_path(root: Path, owner: str) -> Path:
    if not isinstance(owner, str) or not re.fullmatch(r'[\w@.+-]{1,128}', owner) or owner in ('.', '..'):
        raise ValueError('账户标识无效')
    root = root.resolve()
    directory = root / owner / 'analysis_assurance'
    if not directory.resolve().is_relative_to(root):
        raise ValueError('账户目录无效')
    for parent in (root / owner, directory):
        if parent.is_symlink():
            raise ValueError('账户目录不能是符号链接')
    path = directory / 'assurance.sqlite3'
    if path.is_symlink():
        raise ValueError('数据库不能是符号链接')
    return path


@contextmanager
def connect(root: Path, owner: str):
    path = account_path(root, owner)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(path), timeout=10)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=10000')
        version = connection.execute('PRAGMA user_version').fetchone()[0]
        identity = connection.execute('PRAGMA application_id').fetchone()[0]
        if version == 0 and identity == 0:
            if connection.execute('SELECT count(*) FROM sqlite_master').fetchone()[0]:
                raise ValueError('不是分析任务数据库')
            connection.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + f'\nPRAGMA user_version={SCHEMA_VERSION}; PRAGMA application_id={APPLICATION_ID}; COMMIT;')
        elif version != SCHEMA_VERSION or identity != APPLICATION_ID:
            raise ValueError('分析任务数据库版本不兼容')
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('BEGIN IMMEDIATE')
        with connection:
            yield connection
