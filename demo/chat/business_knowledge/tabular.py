"""Interpret irregular spreadsheet regions while preserving every source value."""

from dataclasses import dataclass, replace
import re
from typing import Dict, Iterable, Optional, Tuple

from .headers import canonical, inferred_table, is_header, preferred_identifier, table_metadata
from .models import KnowledgeEntry, LayoutHint, ParseResult
from .safety import bounded_entries


TECHNICAL_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_.$]{1,127}$")
DATA_TYPE = re.compile(
    r"^(?:(?:var)?char2?|n?varchar2?|number|numeric|decimal|integer|int|bigint|smallint|"
    r"float|double|date|datetime|timestamp|clob|blob|text|boolean|bool|raw|long|json|xml)(?:\s*\(.*\))?$",
    re.IGNORECASE,
)
COMBINED_TABLE = re.compile(r"^([A-Za-z][A-Za-z0-9_.$]{1,127})\s*[（(]([^）)]+)[）)]$")
GENERIC_DATA_TYPE = re.compile(r"^[A-Z][A-Z0-9_]*(?:\s*\(.*\))?$")


@dataclass(frozen=True)
class TableState:
    header: Tuple[str, ...] = ()
    roles: Tuple[str, ...] = ()
    mode: str = ""
    section_table: str = ""
    section_description: str = ""
    row_table: str = ""
    interpreted: bool = False
    field_header: Tuple[str, ...] = ()
    field_roles: Tuple[str, ...] = ()


RolePair = Tuple[str, str, str]


def _looks_type(value: str) -> bool:
    return bool(value and (DATA_TYPE.fullmatch(value.strip()) or GENERIC_DATA_TYPE.fullmatch(value.strip())))


def _header_roles(values: Tuple[str, ...], sample: Tuple[str, ...] = ()) -> Tuple[str, ...]:
    roles = tuple(canonical(value) for value in values)
    has_standard_field = any("标准字段名" in value for value in values)
    has_field_meaning = any("字段含义" in value or "字段中文" in value for value in values)
    has_data_type = "data_type" in roles
    resolved = []
    for index, (value, role) in enumerate(zip(values, roles)):
        sample_value = sample[index] if index < len(sample) else ""
        if role == "description" and "字段定义" in value and (
            ((has_standard_field or has_field_meaning) and not has_data_type) or _looks_type(sample_value)
        ):
            role = "data_type"
        if role == "description" and "注释" in value and "table_name" in roles:
            role = "table_description"
        resolved.append(role)
    return tuple(resolved)


def _is_comparison_header(values: Tuple[str, ...]) -> bool:
    normalized = tuple(canonical(value) for value in values)
    return normalized.count("field_name") >= 2 and normalized.count("data_type") >= 2


def _comparison_roles(values: Tuple[str, ...]) -> Tuple[str, ...]:
    roles = ["" for _ in values]
    field_columns = [index for index, value in enumerate(values) if canonical(value) == "field_name"]
    latest = field_columns[-1]
    roles[1 if len(values) > 1 else 0] = "table_name"
    if len(values) > 2:
        roles[2] = "change_type"
    roles[latest] = "field_name"
    for index in range(latest + 1, len(values)):
        role = canonical(values[index])
        if role in {"data_type", "length", "description", "code_values"}:
            roles[index] = role
    return tuple(roles)


def _role_pairs(header: Tuple[str, ...], roles: Tuple[str, ...], values: Tuple[str, ...]) -> Tuple[RolePair, ...]:
    return tuple(
        (header[index] if index < len(header) and header[index] else "列{}".format(index + 1),
         roles[index] if index < len(roles) else "", value)
        for index, value in enumerate(values) if value
    )


def _value(pairs: Tuple[RolePair, ...], name: str) -> str:
    values = tuple(value for _, role, value in pairs if role == name)
    if name in {"table_name", "field_name"} and values:
        legacy_pairs = tuple((key, value) for key, role, value in pairs if role == name)
        return preferred_identifier(legacy_pairs, name) or values[0]
    return "；".join(dict.fromkeys(values))


def _data_type(pairs: Tuple[RolePair, ...]) -> str:
    return _value(pairs, "data_type")


def _field_description(pairs: Tuple[RolePair, ...], field: str) -> str:
    aliases = tuple(value for _, role, value in pairs if role == "field_name" and value != field)
    return _value(pairs, "description") or "；".join(dict.fromkeys(aliases))


def _text(pairs: Tuple[RolePair, ...], table: str = "", description: str = "") -> str:
    prefix = tuple(value for value in (
        "关联表名: " + table if table else "",
        "表中文名: " + description if description else "",
    ) if value)
    return "；".join((*prefix, *("{}: {}".format(key, value) for key, _, value in pairs)))


def _entry_from_role_pairs(
    pairs: Tuple[RolePair, ...], sheet: str, number: int,
    table: str = "", table_description: str = "", confidence: str = "explicit",
) -> KnowledgeEntry:
    actual_table = _value(pairs, "table_name") or table
    field = _value(pairs, "field_name")
    kind = "field" if field else ("table" if actual_table else "reference")
    title = ".".join(value for value in (actual_table, field) if value)
    return KnowledgeEntry(
        kind=kind, title=title or "{} 第{}行".format(sheet or "表格", number),
        text=_text(pairs, actual_table, table_description), table_name=actual_table,
        field_name=field, data_type=_data_type(pairs),
        description=_field_description(pairs, field) or _value(pairs, "table_description"),
        code_values=_value(pairs, "code_values"), sheet_name=sheet,
        row_number=number, confidence=confidence,
    )


def entry_from_pairs(
    pairs: Tuple[Tuple[str, str], ...], sheet: str, number: int,
    table: str = "", table_description: str = "", confidence: str = "explicit",
) -> KnowledgeEntry:
    headers = tuple(key for key, _ in pairs)
    values = tuple(value for _, value in pairs)
    return _entry_from_role_pairs(
        _role_pairs(headers, _header_roles(headers, values), values), sheet, number,
        table, table_description, confidence,
    )


def _metadata_entry(values: Tuple[str, ...], state: TableState, sheet: str, number: int) -> KnowledgeEntry:
    return KnowledgeEntry(
        kind="table", title=state.section_table or state.section_description or "表说明",
        text="；".join(value for value in values if value), table_name=state.section_table,
        description=state.section_description, sheet_name=sheet, row_number=number,
    )


def _metadata_state(state: TableState, metadata: Dict[str, str]) -> TableState:
    table = metadata.get("table_name", state.section_table)
    description = metadata.get("table_description", state.section_description if table == state.section_table else "")
    return replace(state, section_table=table, section_description=description, row_table="")


def _section(values: Tuple[str, ...], state: TableState, following: Tuple[str, ...]) -> Optional[Tuple[str, str, Tuple[str, ...]]]:
    populated = tuple(value for value in values if value)
    if len(populated) == 1:
        match = COMBINED_TABLE.fullmatch(populated[0])
        if match:
            return match.group(1), match.group(2), state.roles
    field_column = next((index for index, role in enumerate(state.roles) if role == "field_name"), -1)
    type_column = next((index for index, role in enumerate(state.roles) if role == "data_type"), -1)
    if field_column >= 0 and field_column < len(values) and "table_name" not in state.roles:
        candidate = values[field_column]
        next_field = following[field_column] if field_column < len(following) else ""
        candidate_type = values[type_column] if 0 <= type_column < len(values) else ""
        next_type = following[type_column] if 0 <= type_column < len(following) else ""
        if (TECHNICAL_IDENTIFIER.fullmatch(candidate) and not _looks_type(candidate_type)
                and TECHNICAL_IDENTIFIER.fullmatch(next_field) and _looks_type(next_type)):
            description = next((value for value in values[field_column + 1:] if value and not TECHNICAL_IDENTIFIER.fullmatch(value)), "")
            return candidate, description, state.roles
    if ((not state.roles or state.mode == "constraint") and len(values) >= 2
            and TECHNICAL_IDENTIFIER.fullmatch(values[1])
            and (len(values) < 4 or not values[3])):
        next_field = following[1] if len(following) > 1 else ""
        next_type = following[3] if len(following) > 3 else ""
        if TECHNICAL_IDENTIFIER.fullmatch(next_field) and bool(next_type):
            roles = state.field_roles or (
                "ordinal", "field_name", "description", "data_type", "primary_key",
                "nullable", "default_value", "description",
            )
            return values[1], values[2] if len(values) > 2 else "", roles
    return None


def _constraint_entry(values: Tuple[str, ...], state: TableState, sheet: str, number: int) -> KnowledgeEntry:
    pairs = _role_pairs(state.header, state.roles, values)
    name = _value(pairs, "constraint_name") or "约束"
    return KnowledgeEntry(
        kind="constraint", title=".".join(value for value in (state.section_table or state.row_table, name) if value),
        text=_text(pairs, state.section_table or state.row_table, state.section_description),
        table_name=state.section_table or state.row_table, description=_value(pairs, "constraint_columns"),
        sheet_name=sheet, row_number=number,
    )


def _data_entry(values: Tuple[str, ...], state: TableState, sheet: str, number: int, inferred: str) -> Tuple[KnowledgeEntry, TableState]:
    pairs = _role_pairs(state.header, state.roles, values)
    explicit_table = _value(pairs, "table_name")
    if explicit_table and explicit_table != state.section_table:
        state = replace(state, section_table="", section_description="")
    row_table = explicit_table or state.row_table
    table = row_table or state.section_table or inferred
    description = state.section_description if table == state.section_table else ""
    confidence = (
        "inferred" if table and not row_table and not state.section_table
        else ("llm_interpreted" if state.interpreted else "explicit")
    )
    entry = _entry_from_role_pairs(pairs, sheet, number, table, description, confidence)
    return entry, replace(state, row_table=row_table)


def _next_nonempty(rows: Tuple[Tuple[int, Tuple[str, ...]], ...], index: int) -> Tuple[str, ...]:
    return next((values for _, values in rows[index + 1:] if any(values)), ())


def _hint_roles(values: Tuple[str, ...], hint: LayoutHint) -> Tuple[str, ...]:
    mapped = dict(hint.column_roles)
    return tuple(mapped.get(index, canonical(value)) for index, value in enumerate(values))


def _entries(
    rows: Tuple[Tuple[int, Tuple[str, ...]], ...], sheet: str, source_name: str,
    hint: Optional[LayoutHint] = None,
) -> Iterable[KnowledgeEntry]:
    hinted = hint is not None and hint.layout_type != "reference"
    if hinted and hint.header_row == 0:
        width = max((len(values) for _, values in rows), default=0)
        roles = tuple(dict(hint.column_roles).get(index, "") for index in range(width))
        mode = "table" if hint.layout_type == "table_directory" else "field"
        header = tuple("列{}".format(i + 1) for i in range(width))
        state = TableState(
            header=header, roles=roles, mode=mode, interpreted=True,
            field_header=header if mode == "field" else (), field_roles=roles if mode == "field" else (),
        )
    else:
        state = TableState()
    inferred = inferred_table(sheet, source_name)
    for index, (number, values) in enumerate(rows):
        if not any(values):
            state = replace(state, row_table="")
            continue
        following = _next_nonempty(rows, index)
        if hinted and number == hint.header_row:
            roles = _hint_roles(values, hint)
            mode = "table" if hint.layout_type == "table_directory" else "field"
            state = replace(
                state, header=values, roles=roles, mode=mode, interpreted=True,
                field_header=values if mode == "field" else state.field_header,
                field_roles=roles if mode == "field" else state.field_roles,
            )
            continue
        if _is_comparison_header(values):
            roles = _comparison_roles(values)
            state = replace(state, header=values, roles=roles, mode="field", field_header=values, field_roles=roles)
            continue
        if is_header(values):
            roles = _header_roles(values, following)
            mode = "constraint" if "constraint_name" in roles else ("field" if "field_name" in roles else "table")
            state = replace(
                state, header=values, roles=roles, mode=mode,
                field_header=values if mode == "field" else state.field_header,
                field_roles=roles if mode == "field" else state.field_roles,
            )
            continue
        metadata = table_metadata(values)
        if metadata:
            state = _metadata_state(state, metadata)
            yield _metadata_entry(values, state, sheet, number)
            continue
        section = _section(values, state, following)
        if section:
            table, description, roles = section
            remembered_header = state.field_header if roles == state.field_roles else ()
            active_header = remembered_header or (
                state.header if state.mode != "constraint" and state.header else
                tuple("列{}".format(i + 1) for i in range(len(roles)))
            )
            state = replace(
                state, section_table=table, section_description=description, row_table="",
                header=active_header, roles=roles, mode="field",
                field_header=active_header, field_roles=roles,
            )
            yield _metadata_entry(values, state, sheet, number)
            continue
        if state.mode == "constraint":
            yield _constraint_entry(values, state, sheet, number)
            continue
        if state.header:
            entry, state = _data_entry(values, state, sheet, number, inferred)
            yield entry
            continue
        yield KnowledgeEntry(
            kind="reference", title="{} 第{}行".format(sheet or source_name, number),
            text="；".join("列{}: {}".format(i + 1, value) for i, value in enumerate(values) if value),
            sheet_name=sheet, row_number=number,
        )


def parse_rows(
    rows: Iterable[Tuple[int, Tuple[str, ...]]], sheet_name: str, source_name: str,
    hint: Optional[LayoutHint] = None,
) -> ParseResult:
    entries = tuple(bounded_entries(_entries(tuple(rows), sheet_name, source_name, hint)))
    warnings = tuple(message for condition, message in (
        (bool(entries) and all(item.kind == "reference" for item in entries),
         "{}：未识别到字段结构，内容已保留为参考资料，请启用智能理解或人工检查。".format(sheet_name or source_name)),
        (any(item.confidence == "inferred" for item in entries),
         "{}：部分表名仅由文件名或工作表名推测，使用前请核实。".format(sheet_name or source_name)),
        (any(item.kind == "field" and not item.table_name for item in entries),
         "{}：部分字段缺少明确表名，未自动关联真实数据表。".format(sheet_name or source_name)),
    ) if condition)
    return ParseResult(entries=entries, warnings=warnings)
