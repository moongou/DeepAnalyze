"""Turn bounded spreadsheet rows into evidence without discarding unknown columns."""

from dataclasses import dataclass, replace
from typing import Dict, Iterable, Tuple

from .headers import canonical, inferred_table, is_header, preferred_identifier, table_metadata
from .models import KnowledgeEntry, ParseResult
from .safety import bounded_entries


@dataclass(frozen=True)
class TableState:
    header: Tuple[str, ...] = ()
    section_table: str = ""
    section_description: str = ""
    row_table: str = ""


def _pairs(header: Tuple[str, ...], values: Tuple[str, ...]) -> Tuple[Tuple[str, str], ...]:
    return tuple(
        ((header[index] if index < len(header) and header[index] else "列{}".format(index + 1)), value)
        for index, value in enumerate(values) if value
    )


def _value(pairs: Tuple[Tuple[str, str], ...], name: str) -> str:
    if name in {"table_name", "field_name"}:
        return preferred_identifier(pairs, name)
    return "；".join(dict.fromkeys(value for key, value in pairs if canonical(key) == name))


def _field_description(pairs: Tuple[Tuple[str, str], ...], field: str) -> str:
    aliases = tuple(value for key, value in pairs if canonical(key) == "field_name" and value != field)
    return _value(pairs, "description") or "；".join(dict.fromkeys(aliases))


def _text(pairs: Tuple[Tuple[str, str], ...], table: str = "", description: str = "") -> str:
    prefix = tuple(value for value in (
        "关联表名: " + table if table else "",
        "表中文名: " + description if description else "",
    ) if value)
    return "；".join((*prefix, *("{}: {}".format(key, value) for key, value in pairs)))


def entry_from_pairs(
    pairs: Tuple[Tuple[str, str], ...], sheet: str, number: int,
    table: str = "", table_description: str = "", confidence: str = "explicit",
) -> KnowledgeEntry:
    actual_table = _value(pairs, "table_name") or table
    field = _value(pairs, "field_name")
    kind = "field" if field else ("table" if actual_table else "reference")
    title = ".".join(value for value in (actual_table, field) if value)
    return KnowledgeEntry(
        kind=kind, title=title or "{} 第{}行".format(sheet or "表格", number),
        text=_text(pairs, actual_table, table_description), table_name=actual_table,
        field_name=field, data_type=_value(pairs, "data_type"),
        description=_field_description(pairs, field) or _value(pairs, "table_description"),
        code_values=_value(pairs, "code_values"), sheet_name=sheet,
        row_number=number, confidence=confidence,
    )


def _metadata_entry(
    values: Tuple[str, ...], metadata: Dict[str, str], state: TableState, sheet: str, number: int,
) -> KnowledgeEntry:
    return KnowledgeEntry(
        kind="table", title=state.section_table or metadata.get("table_description", "表说明"),
        text="；".join(value for value in values if value), table_name=state.section_table,
        description=state.section_description, sheet_name=sheet, row_number=number,
    )


def _metadata_state(state: TableState, metadata: Dict[str, str]) -> TableState:
    table = metadata.get("table_name", state.section_table)
    description = metadata.get("table_description", state.section_description if table == state.section_table else "")
    return replace(state, section_table=table, section_description=description, row_table="")


def _data_entry(
    values: Tuple[str, ...], state: TableState, sheet: str, number: int, inferred: str,
) -> Tuple[KnowledgeEntry, TableState]:
    pairs = _pairs(state.header, values)
    explicit_table = _value(pairs, "table_name")
    if explicit_table and explicit_table != state.section_table:
        state = replace(state, section_table="", section_description="")
    row_table = explicit_table or state.row_table
    table = row_table or state.section_table or inferred
    description = state.section_description if table == state.section_table else ""
    confidence = "inferred" if table and not row_table and not state.section_table else "explicit"
    entry = entry_from_pairs(pairs, sheet, number, table, description, confidence)
    return entry, replace(state, row_table=row_table)


def _entries(
    rows: Iterable[Tuple[int, Tuple[str, ...]]], sheet: str, source_name: str,
) -> Iterable[KnowledgeEntry]:
    state = TableState()
    inferred = inferred_table(sheet, source_name)
    for number, values in rows:
        if not any(values):
            state = replace(state, row_table="")
            continue
        if is_header(values):
            state = replace(state, header=values)
            continue
        metadata = table_metadata(values)
        if metadata:
            state = _metadata_state(state, metadata)
            yield _metadata_entry(values, metadata, state, sheet, number)
            continue
        if state.header:
            entry, state = _data_entry(values, state, sheet, number, inferred)
            yield entry
            continue
        yield KnowledgeEntry(
            kind="reference", title="{} 第{}行".format(sheet or source_name, number),
            text=_text(_pairs((), values)), sheet_name=sheet, row_number=number,
        )


def parse_rows(
    rows: Iterable[Tuple[int, Tuple[str, ...]]], sheet_name: str, source_name: str,
) -> ParseResult:
    entries = tuple(bounded_entries(_entries(rows, sheet_name, source_name)))
    warnings = tuple(message for condition, message in (
        (bool(entries) and not any(item.kind == "field" for item in entries),
         "{}：未识别到字段表头，内容已保留为参考资料，请人工检查。".format(sheet_name or source_name)),
        (any(item.confidence == "inferred" for item in entries),
         "{}：部分表名仅由文件名或工作表名推测，使用前请核实。".format(sheet_name or source_name)),
        (any(item.kind == "field" and not item.table_name for item in entries),
         "{}：部分字段缺少明确表名，未自动关联真实数据表。".format(sheet_name or source_name)),
    ) if condition)
    return ParseResult(entries=entries, warnings=warnings)
