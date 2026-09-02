"""Bounded reads and archive checks; no extraction or external XML resolution."""

from pathlib import Path, PurePosixPath
import stat
from typing import Iterable, Tuple
import zipfile

from .models import KnowledgeEntry, KnowledgeImportError, MAX_FILE_BYTES, ParseResult


MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 4096
MAX_ARCHIVE_RATIO = 200
# 65,536 is the natural row extent of legacy BIFF/ET workbooks.  A number of
# otherwise small dictionary sheets carry that extent because of formatting or
# a table located near the bottom of the sheet, so 50,000 rejected valid data.
# Text and entry budgets below still bound CPU, memory, and SQLite growth.
MAX_ROWS = 100_000
MAX_COLUMNS = 256
MAX_SHEETS = 256
MAX_CELL_CHARS = 16_384
MAX_TEXT_CHARS = 8 * 1024 * 1024
MAX_ENTRIES = 100_000
CHUNK_CHARS = 2400
READ_CHUNK_BYTES = 64 * 1024


def require_file(path: Path) -> None:
    try:
        info = path.stat()
    except OSError as error:
        raise KnowledgeImportError("无法读取导入文件，请检查文件是否存在及读取权限。", "invalid_file") from error
    if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
        raise KnowledgeImportError("请提供非空的普通文件。", "invalid_file")
    if info.st_size > MAX_FILE_BYTES:
        raise KnowledgeImportError("文件超过 32 MiB，请拆分后导入。", "limit_exceeded")


def read_bytes(path: Path) -> bytes:
    with path.open("rb") as stream:
        payload = stream.read(MAX_FILE_BYTES + 1)
    if len(payload) > MAX_FILE_BYTES:
        raise KnowledgeImportError("文件超过 32 MiB，请拆分后导入。", "limit_exceeded")
    return payload


def decode_text(payload: bytes) -> str:
    encodings = ("utf-16",) if payload.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            text = payload.decode(encoding)
        except UnicodeError:
            continue
        if "\x00" in text:
            raise KnowledgeImportError("文本包含二进制数据，请转换为 UTF-8 文本后导入。", "invalid_file")
        if len(text) > MAX_TEXT_CHARS:
            raise KnowledgeImportError("文本内容过大，请拆分后导入。", "limit_exceeded")
        return text
    raise KnowledgeImportError("无法识别文本编码，请另存为 UTF-8 后导入。", "invalid_file")


def cell_text(value: object) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) > MAX_CELL_CHARS:
        raise KnowledgeImportError("单元格内容过长，请拆分后导入。", "limit_exceeded")
    return text


def bounded_rows(rows: Iterable[Tuple[str, ...]]) -> Iterable[Tuple[int, Tuple[str, ...]]]:
    total_chars = 0
    for number, row in enumerate(rows, start=1):
        if number > MAX_ROWS or len(row) > MAX_COLUMNS:
            raise KnowledgeImportError("表格行列数超过限额，请拆分后导入。", "limit_exceeded")
        values = tuple(cell_text(value) for value in row)
        total_chars += sum(len(value) for value in values)
        if total_chars > MAX_TEXT_CHARS:
            raise KnowledgeImportError("表格文本过大，请拆分后导入。", "limit_exceeded")
        yield number, values


def _check_member(info: zipfile.ZipInfo) -> None:
    member = PurePosixPath(info.filename)
    if member.is_absolute() or ".." in member.parts or "\\" in info.filename:
        raise KnowledgeImportError("文件包含不安全的压缩包路径。", "invalid_file")
    if info.flag_bits & 1:
        raise KnowledgeImportError("请先离线解除文件密码保护后再导入。", "needs_conversion")
    if info.file_size > MAX_ARCHIVE_BYTES or info.file_size > max(info.compress_size, 1) * MAX_ARCHIVE_RATIO:
        raise KnowledgeImportError("压缩文件展开比例或大小超过安全限额。", "limit_exceeded")


def _scan_xml(archive: zipfile.ZipFile, name: str) -> None:
    previous = b""
    with archive.open(name) as stream:
        while True:
            chunk = stream.read(READ_CHUNK_BYTES)
            if not chunk:
                return
            sample = (previous + chunk).replace(b"\x00", b"").upper()
            if b"<!DOCTYPE" in sample or b"<!ENTITY" in sample:
                raise KnowledgeImportError("文件含 XML 实体或 DTD 声明，无法安全导入。", "invalid_file")
            previous = chunk[-32:]


def validate_archive(path: Path) -> Tuple[str, ...]:
    with zipfile.ZipFile(path) as archive:
        members = tuple(archive.infolist())
        names = tuple(info.filename for info in members)
        if len(members) > MAX_ARCHIVE_MEMBERS or sum(info.file_size for info in members) > MAX_ARCHIVE_BYTES:
            raise KnowledgeImportError("压缩文件条目或展开总大小超过安全限额。", "limit_exceeded")
        if len(set(names)) != len(names):
            raise KnowledgeImportError("压缩文件包含重复条目。", "invalid_file")
        for info in members:
            _check_member(info)
        for name in names:
            if name.lower().endswith((".xml", ".rels")):
                _scan_xml(archive, name)
        return names


def checked_result(result: ParseResult) -> ParseResult:
    if not result.entries:
        raise KnowledgeImportError("文件中没有可导入的非空内容。", "invalid_file")
    if len(result.entries) > MAX_ENTRIES or sum(len(item.text) for item in result.entries) > MAX_TEXT_CHARS:
        raise KnowledgeImportError("解析内容超过限额，请拆分后导入。", "limit_exceeded")
    return result


def bounded_entries(entries: Iterable[KnowledgeEntry]) -> Iterable[KnowledgeEntry]:
    """Check expanded evidence while streaming, before allocating a full result."""
    total_chars = 0
    for number, entry in enumerate(entries, start=1):
        total_chars += len(entry.text)
        if number > MAX_ENTRIES or total_chars > MAX_TEXT_CHARS:
            raise KnowledgeImportError("解析内容超过限额，请拆分后导入。", "limit_exceeded")
        yield entry
