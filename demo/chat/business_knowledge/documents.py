"""Offline business-rule readers; legacy Word uses only a bounded antiword process."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import BinaryIO, Iterable

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .models import KnowledgeEntry, KnowledgeImportError, ParseResult
from .safety import CHUNK_CHARS, MAX_TEXT_CHARS, decode_text, read_bytes


ANTIWORD_TIMEOUT_SECONDS = 15
ANTIWORD_MAX_OUTPUT_BYTES = 16 * 1024 * 1024
PROCESS_POLL_SECONDS = 0.05


def _rule_entries(blocks: Iterable[str], source_name: str) -> Iterable[KnowledgeEntry]:
    total_chars = 0
    number = 0
    for block in blocks:
        text = block.strip()
        total_chars += len(text)
        if total_chars > MAX_TEXT_CHARS:
            raise KnowledgeImportError("文档文本超过限额，请拆分后导入。", "limit_exceeded")
        for offset in range(0, len(text), CHUNK_CHARS):
            number += 1
            yield KnowledgeEntry(
                kind="rule", title="{} · 片段{}".format(source_name, number),
                text=text[offset:offset + CHUNK_CHARS], row_number=number,
            )


def _table_blocks(table: Table) -> Iterable[str]:
    for row in table.rows:
        values = tuple(cell.text for cell in row.cells)
        if any(value.strip() for value in values):
            yield " | ".join(values)


def _docx_blocks(path: Path) -> Iterable[str]:
    document = Document(str(path))
    for element in document.element.body.iterchildren():
        if element.tag.endswith("}p"):
            yield Paragraph(element, document).text
        elif element.tag.endswith("}tbl"):
            yield from _table_blocks(Table(element, document))


def parse_docx(path: Path) -> ParseResult:
    return ParseResult(entries=tuple(_rule_entries(_docx_blocks(path), path.name)), detected_format="docx")


def parse_text(path: Path) -> ParseResult:
    return ParseResult(
        entries=tuple(_rule_entries((decode_text(read_bytes(path)),), path.name)),
        detected_format=path.suffix.lower().lstrip("."),
    )


def _wait_for_antiword(process: subprocess.Popen, output: BinaryIO) -> None:
    deadline = time.monotonic() + ANTIWORD_TIMEOUT_SECONDS
    while process.poll() is None:
        if os.fstat(output.fileno()).st_size > ANTIWORD_MAX_OUTPUT_BYTES:
            raise KnowledgeImportError("Word 文本输出超过限额，请拆分或转换后导入。", "limit_exceeded")
        if time.monotonic() > deadline:
            raise KnowledgeImportError("旧版 Word 解析超时，请离线转为 docx 后导入。", "needs_conversion")
        try:
            process.wait(timeout=PROCESS_POLL_SECONDS)
        except subprocess.TimeoutExpired:
            continue


def _antiword_text(path: Path, executable: str) -> str:
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(
            [executable, "-m", "UTF-8.txt", str(path.resolve())],
            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
            shell=False,
        )
        try:
            _wait_for_antiword(process, output)
            if process.returncode != 0:
                raise KnowledgeImportError("旧版 Word 无法解析，请用 WPS 或 LibreOffice 离线转为 docx。", "needs_conversion")
            output.seek(0)
            payload = output.read(ANTIWORD_MAX_OUTPUT_BYTES + 1)
            if len(payload) > ANTIWORD_MAX_OUTPUT_BYTES:
                raise KnowledgeImportError("Word 文本输出超过限额，请拆分后导入。", "limit_exceeded")
            return decode_text(payload)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()


def parse_doc(path: Path) -> ParseResult:
    executable = shutil.which("antiword")
    if not executable:
        raise KnowledgeImportError("旧版 .doc 需要 antiword；也可用 WPS 或 LibreOffice 离线转为 docx 后导入。", "needs_conversion")
    return ParseResult(
        entries=tuple(_rule_entries((_antiword_text(path, executable),), path.name)),
        detected_format="doc",
        warnings=("旧版 Word 已通过只读文本转换解析；复杂表格结构请另存为 docx 核实。",),
    )
