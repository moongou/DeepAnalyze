"""Safe, deterministic import of one local dictionary or business-rule document."""

from contextlib import ExitStack
import csv
from datetime import date, datetime
import io
import json
from pathlib import Path
import struct
from typing import Iterable, Optional, Tuple
import zipfile
import zlib

from openpyxl import load_workbook
import xlrd

from . import safety
from .documents import parse_doc, parse_docx, parse_text
from .et_conversion import converted_et
from .interpretation import InterpretationError, LLMLayoutInterpreter, workbook_profile
from .models import KnowledgeEntry, KnowledgeImportError, ParseResult
from .safety import bounded_entries, bounded_rows, cell_text, checked_result, decode_text, read_bytes, require_file, validate_archive
from .tabular import entry_from_pairs, parse_rows


SUPPORTED_SUFFIXES = frozenset((".xlsx", ".xls", ".et", ".csv", ".docx", ".doc", ".txt", ".md", ".json"))
SPREADSHEET_SUFFIXES = frozenset((".xlsx", ".xls", ".et"))
OOXML_MAGIC = b"PK\x03\x04"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
BIFF_MAGICS = (b"\x09\x00", b"\x09\x02", b"\x09\x04", b"\x09\x08")
UNEVALUATED_FORMULA = "[未计算公式: "
MAX_ZERO_PAD_WIDTH = 32


def _combine(results: Iterable[ParseResult], detected_format: str) -> ParseResult:
    entries: Tuple[KnowledgeEntry, ...] = ()
    warnings: Tuple[str, ...] = ()
    total_chars = 0
    for result in results:
        total_chars += sum(len(item.text) for item in result.entries)
        if total_chars > safety.MAX_TEXT_CHARS or len(entries) + len(result.entries) > safety.MAX_ENTRIES:
            raise KnowledgeImportError("文件解析内容超过限额，请拆分后导入。", "limit_exceeded")
        entries = (*entries, *result.entries)
        warnings = tuple(dict.fromkeys((*warnings, *result.warnings)))
    return ParseResult(entries=entries, warnings=warnings, detected_format=detected_format)


def _formatted_integer(value: int, number_format: str) -> str:
    if 1 < len(number_format) <= MAX_ZERO_PAD_WIDTH and set(number_format) == {"0"}:
        return ("-" if value < 0 else "") + str(abs(value)).zfill(len(number_format))
    return str(value)


def _xlsx_value(cell: object, cached: object) -> str:
    value = getattr(cell, "value", None)
    if getattr(cell, "data_type", "") == "f":
        saved_value = getattr(cached, "value", None)
        return cell_text(saved_value) if saved_value is not None else cell_text(UNEVALUATED_FORMULA + str(value) + "]")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    number_format = getattr(cell, "number_format", "")
    if isinstance(value, int) and not isinstance(value, bool):
        return _formatted_integer(value, number_format)
    return cell_text(value)


def _xlsx_rows(worksheet: object, cached: object) -> Iterable[Tuple[str, ...]]:
    if (worksheet.max_row or 0) > safety.MAX_ROWS or (worksheet.max_column or 0) > safety.MAX_COLUMNS:
        raise KnowledgeImportError("工作表行列数超过限额，请拆分后导入。", "limit_exceeded")
    worksheet.reset_dimensions()
    cached.reset_dimensions()
    for row, saved in zip(worksheet.iter_rows(), cached.iter_rows()):
        if len(row) > safety.MAX_COLUMNS:
            raise KnowledgeImportError("工作表列数超过限额，请拆分后导入。", "limit_exceeded")
        yield tuple(_xlsx_value(cell, saved[index] if index < len(saved) else None) for index, cell in enumerate(row))


SheetRows = Tuple[str, Tuple[Tuple[int, Tuple[str, ...]], ...]]


def _parse_sheet_rows(
    sheets: Tuple[SheetRows, ...], path: Path, detected_format: str,
    interpreter: Optional[LLMLayoutInterpreter], understanding: str,
) -> ParseResult:
    initial = tuple(parse_rows(rows, name, path.name) for name, rows in sheets)
    ambiguous_names = frozenset(
        name for (name, _), result in zip(sheets, initial) if result.warnings
    )
    ambiguous = bool(ambiguous_names)
    should_interpret = interpreter is not None and (understanding == "llm" or (understanding == "auto" and ambiguous))
    if not should_interpret:
        return _combine(initial, detected_format)
    try:
        profile = workbook_profile(path.name, sheets)
        hints = {
            hint.sheet_name: hint for hint in interpreter.interpret(profile)
            if understanding == "llm" or hint.sheet_name in ambiguous_names
        }
    except InterpretationError as error:
        combined = _combine(initial, detected_format)
        return ParseResult(combined.entries, (*combined.warnings, str(error)), detected_format)
    interpreted = []
    for index, (name, rows) in enumerate(sheets):
        if name not in hints:
            interpreted.append(initial[index])
            continue
        candidate = parse_rows(rows, name, path.name, hints[name])
        baseline_score = _structure_score(initial[index])
        interpreted.append(candidate if _structure_score(candidate) >= baseline_score else initial[index])
    combined = _combine(tuple(interpreted), detected_format)
    if not hints:
        return ParseResult(
            combined.entries,
            (*combined.warnings, "智能理解模型未给出达到置信度阈值的布局建议，已保留规则解析结果。"),
            detected_format,
        )
    return combined


def _structure_score(result: ParseResult) -> Tuple[int, int, int]:
    linked_fields = sum(item.kind == "field" and bool(item.table_name) for item in result.entries)
    structured = sum(item.kind in {"field", "table", "constraint"} for item in result.entries)
    references = sum(item.kind == "reference" for item in result.entries)
    return linked_fields, structured, -references


def _xlsx_sheets(path: Path) -> Tuple[SheetRows, ...]:
    with ExitStack() as stack:
        raw_stream = stack.enter_context(path.open("rb"))
        cached_stream = stack.enter_context(path.open("rb"))
        workbook = load_workbook(raw_stream, read_only=True, data_only=False, keep_links=False)
        stack.callback(workbook.close)
        cached = load_workbook(cached_stream, read_only=True, data_only=True, keep_links=False)
        stack.callback(cached.close)
        if len(workbook.sheetnames) > safety.MAX_SHEETS:
            raise KnowledgeImportError("工作表数量超过限额，请拆分后导入。", "limit_exceeded")
        return tuple(
            (name, tuple(bounded_rows(_xlsx_rows(workbook[name], cached[name]))))
            for name in workbook.sheetnames
        )


def _xls_value(cell: object, workbook: object) -> str:
    if cell.ctype == xlrd.XL_CELL_DATE:
        return xlrd.xldate_as_datetime(cell.value, workbook.datemode).isoformat()
    if cell.ctype == xlrd.XL_CELL_NUMBER and float(cell.value).is_integer():
        style = workbook.xf_list[cell.xf_index]
        number_format = workbook.format_map.get(style.format_key)
        return _formatted_integer(int(cell.value), number_format.format_str if number_format else "")
    if cell.ctype == xlrd.XL_CELL_ERROR:
        return "[Excel错误单元格: {}]".format(xlrd.error_text_from_code.get(cell.value, "未知错误"))
    return cell_text(cell.value)


def _xls_sheets(path: Path) -> Tuple[SheetRows, ...]:
    workbook = xlrd.open_workbook(str(path), on_demand=True, ragged_rows=True, formatting_info=True)
    try:
        if workbook.nsheets > safety.MAX_SHEETS:
            raise KnowledgeImportError("工作表数量超过限额，请拆分后导入。", "limit_exceeded")
        sheets = []
        for index in range(workbook.nsheets):
            sheet = workbook.sheet_by_index(index)
            if sheet.nrows > safety.MAX_ROWS or sheet.ncols > safety.MAX_COLUMNS:
                raise KnowledgeImportError("工作表行列数超过限额，请拆分后导入。", "limit_exceeded")
            rows = (tuple(_xls_value(cell, workbook) for cell in sheet.row(row)) for row in range(sheet.nrows))
            sheets.append((sheet.name, tuple(bounded_rows(rows))))
            workbook.unload_sheet(index)
        return tuple(sheets)
    finally:
        workbook.release_resources()


def _spreadsheet(
    path: Path, magic: bytes, interpreter: Optional[LLMLayoutInterpreter] = None,
    understanding: str = "rules",
) -> ParseResult:
    if magic.startswith(OOXML_MAGIC):
        names = validate_archive(path)
        if "xl/workbook.xml" not in names:
            raise KnowledgeImportError("文件不是受支持的 Excel 工作簿，请另存为 xlsx。", "needs_conversion")
        result = _parse_sheet_rows(_xlsx_sheets(path), path, "ooxml", interpreter, understanding)
        formula_warnings = tuple(
            "{}：部分公式没有保存计算结果，已保留未计算公式，未执行求值。".format(sheet)
            for sheet in dict.fromkeys(item.sheet_name for item in result.entries if UNEVALUATED_FORMULA in item.text)
        )
        return ParseResult(result.entries, (*result.warnings, *formula_warnings), result.detected_format)
    if magic.startswith((OLE_MAGIC, *BIFF_MAGICS)):
        try:
            result = _parse_sheet_rows(_xls_sheets(path), path, "biff", interpreter, understanding)
        except (xlrd.XLRDError, xlrd.compdoc.CompDocError, struct.error) as error:
            code = "needs_conversion" if path.suffix.lower() == ".et" else "invalid_file"
            raise KnowledgeImportError("旧版表格无法读取，请用 WPS 或 LibreOffice 离线转为 xlsx。", code) from error
        return ParseResult(
            entries=result.entries, detected_format=result.detected_format,
            warnings=(*result.warnings, "BIFF 表格仅使用已保存的值，不计算公式；请核实源文件公式已有计算结果。"),
        )
    code = "needs_conversion" if path.suffix.lower() == ".et" else "invalid_file"
    raise KnowledgeImportError("无法识别表格格式，请用 WPS 或 LibreOffice 离线转为 xlsx 后导入。", code)


def _et(
    path: Path, magic: bytes, interpreter: Optional[LLMLayoutInterpreter] = None,
    understanding: str = "rules",
) -> ParseResult:
    try:
        return _spreadsheet(path, magic, interpreter, understanding)
    except KnowledgeImportError as error:
        if error.code != "needs_conversion":
            raise
    with converted_et(path) as converted:
        with converted.open("rb") as stream:
            converted_magic = stream.read(8)
        try:
            result = _spreadsheet(converted, converted_magic, interpreter, understanding)
        except KnowledgeImportError as error:
            if error.code == "invalid_file":
                raise KnowledgeImportError("ET 自动转换结果无法安全解析；请保留该文件并联系管理员提供样本以扩展兼容性。", "needs_conversion") from error
            raise
    return ParseResult(
        entries=result.entries,
        detected_format="et-converted",
        warnings=(*result.warnings, "ET 已由本机 LibreOffice 自动转换为 XLSX 后解析；未执行宏或公式计算，请核实保存的公式结果。"),
    )


def _csv(path: Path) -> ParseResult:
    text = decode_text(read_bytes(path))
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    rows = (tuple(row) for row in csv.reader(io.StringIO(text), dialect, strict=True))
    return _combine((parse_rows(bounded_rows(rows), "", path.name),), "csv")


def _json_records(payload: object) -> Tuple[dict, ...]:
    if isinstance(payload, dict):
        records = payload.get("entries", payload.get("items", [payload]))
    else:
        records = payload
    if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
        raise KnowledgeImportError("JSON 应为对象列表，或含 entries/items 列表的数据字典。", "invalid_file")
    if len(records) > safety.MAX_ROWS:
        raise KnowledgeImportError("JSON 条目超过限额，请拆分后导入。", "limit_exceeded")
    return tuple(records)


def _json_value(value: object) -> str:
    return cell_text(json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value)


def _json_entries(records: Tuple[dict, ...], source_name: str) -> Iterable[KnowledgeEntry]:
    for number, row in enumerate(records, start=1):
        if len(row) > safety.MAX_COLUMNS:
            raise KnowledgeImportError("JSON 字段数超过限额，请拆分后导入。", "limit_exceeded")
        pairs = tuple((cell_text(key), _json_value(value)) for key, value in row.items() if value is not None)
        entry = entry_from_pairs(pairs, "", number)
        if str(row.get("kind", "")).lower() in {"rule", "business_rule"}:
            entry = KnowledgeEntry(kind="rule", title=cell_text(row.get("title") or source_name), text=entry.text, row_number=number)
        if entry.text:
            yield entry


def _json(path: Path) -> ParseResult:
    records = _json_records(json.loads(decode_text(read_bytes(path))))
    entries = tuple(bounded_entries(_json_entries(records, path.name)))
    warnings = ("部分 JSON 内容未识别为结构化字典，已保留为参考资料。",) if any(item.kind == "reference" for item in entries) else ()
    return ParseResult(entries=entries, warnings=warnings, detected_format="json")


def _parse(
    path: Path, interpreter: Optional[LLMLayoutInterpreter] = None,
    understanding: str = "rules",
) -> ParseResult:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise KnowledgeImportError("不支持此扩展名，请使用表格、Word、JSON 或文本文件。", "unsupported")
    require_file(path)
    with path.open("rb") as stream:
        magic = stream.read(8)
    if suffix == ".et":
        return _et(path, magic, interpreter, understanding)
    if suffix in SPREADSHEET_SUFFIXES:
        return _spreadsheet(path, magic, interpreter, understanding)
    if suffix == ".docx":
        validate_archive(path)
        return parse_docx(path)
    readers = {".csv": _csv, ".json": _json, ".doc": parse_doc, ".txt": parse_text, ".md": parse_text}
    return readers[suffix](path)


def parse_file(
    path: Path, interpreter: Optional[LLMLayoutInterpreter] = None,
    understanding: str = "rules",
) -> ParseResult:
    """Read one bounded file; errors never disguise an incomplete parse as success."""
    try:
        if understanding not in {"rules", "auto", "llm"}:
            raise KnowledgeImportError("智能理解模式必须是 rules、auto 或 llm。", "invalid_option")
        return checked_result(_parse(Path(path), interpreter, understanding))
    except KnowledgeImportError:
        raise
    except (OSError, ValueError, KeyError, TypeError, EOFError, SyntaxError, RuntimeError, zipfile.BadZipFile, csv.Error, zlib.error) as error:
        raise KnowledgeImportError("文件损坏或内容格式不受支持，请检查后重新导入。", "invalid_file") from error
