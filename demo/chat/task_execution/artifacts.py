"""Inspect bounded local artifacts without accepting model-supplied metadata."""
from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from .contracts import LedgerError

MAX_ARTIFACT_BYTES = 128 * 1024 * 1024


def _artifact_path(workspace, value):
    root = Path(workspace).resolve()
    supplied = Path(value)
    candidate = supplied if supplied.is_absolute() else root / supplied
    if candidate.is_symlink() or any(parent.is_symlink() for parent in candidate.parents if parent != root):
        raise LedgerError('产物路径不能是符号链接')
    path = candidate.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise LedgerError('产物不存在或不属于当前工作区')
    if not 0 < path.stat().st_size <= MAX_ARTIFACT_BYTES:
        raise LedgerError('产物为空或超过检查限额')
    return root, path


def inspect_artifact(workspace, value):
    root, path = _artifact_path(workspace, value)
    with path.open('rb') as handle:
        digest = hashlib.sha256()
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    columns, rows = [], None
    try:
        if path.suffix.lower() == '.csv':
            with path.open(encoding='utf-8-sig', newline='') as handle:
                reader = csv.reader(handle)
                columns = next(reader, [])
                rows = sum(1 for _ in reader)
        elif path.suffix.lower() == '.parquet':
            from pyarrow.parquet import ParquetFile
            parquet = ParquetFile(path)
            try:
                columns, rows = parquet.schema_arrow.names, parquet.metadata.num_rows
            finally:
                parquet.close()
    except (OSError, UnicodeError, csv.Error, ValueError, ImportError) as exc:
        raise LedgerError('无法校验产物结构') from exc
    relative = path.relative_to(root).as_posix()
    format_verified = _verify_document(path)
    return {'id': digest.hexdigest()[:20], 'path': relative, 'sha256': digest.hexdigest(),
            'columns': columns, 'rows': rows, 'size_bytes': path.stat().st_size,
            'verified': True, 'format_verified': format_verified}


def _verify_document(path):
    if path.suffix.lower() == '.pdf':
        with path.open('rb') as handle:
            header = handle.read(8)
            handle.seek(max(0, path.stat().st_size - 1024))
            footer = handle.read()
        if not header.startswith(b'%PDF-') or b'%%EOF' not in footer:
            raise LedgerError('PDF文件签名或结束结构无效')
        return True
    if path.suffix.lower() in ('.md', '.markdown'):
        try:
            return bool(path.read_text(encoding='utf-8-sig').strip())
        except UnicodeError as exc:
            raise LedgerError('Markdown文件编码无效') from exc
    return False


def valid_artifact(artifact, requirement):
    if not isinstance(artifact, dict) or artifact.get('verified') is not True:
        return False
    path = artifact.get('path', '')
    digest = artifact.get('sha256', '')
    suffix = requirement.get('artifact_suffix', '')
    rows = artifact.get('rows')
    return (isinstance(path, str) and bool(path) and len(digest) == 64
            and (not suffix or path.lower().endswith(suffix))
            and set(requirement.get('columns', [])).issubset(artifact.get('columns', []))
            and (not requirement.get('min_rows') or type(rows) is int and rows >= requirement['min_rows']))


def strong_artifact(artifact, requirement):
    """Structural delivery checks do not establish the truth of report conclusions."""
    if not valid_artifact(artifact, requirement):
        return False
    suffix = Path(artifact['path']).suffix.lower()
    columns = requirement.get('columns', [])
    if suffix in ('.csv', '.parquet') or columns:
        return bool(columns) and (requirement.get('min_rows', 0) >= 1 or requirement.get('allow_empty') is True)
    return suffix in ('.md', '.markdown', '.pdf') and artifact.get('format_verified') is True
