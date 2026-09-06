"""Conservative dictionary header matching and explicit table metadata."""

from pathlib import Path
import re
from typing import Dict, Optional, Tuple


ALIASES = {
    "ordinal": frozenset(("no", "number", "序号", "字段序号", "顺序号")),
    "table_name": frozenset(("table", "tablename", "表", "表名", "数据表", "数据表名", "表英文名", "英文表名", "表英文名称", "物理表名")),
    "table_description": frozenset(("tabledescription", "tablecomment", "表中文名", "中文表名", "表中文名称", "表说明", "表描述", "表注释")),
    "field_name": frozenset(("field", "column", "fieldname", "columnname", "fieldcode", "columncode", "字段", "字段名", "字段名称", "标准字段名", "字段英文名", "字段英文名称", "物理字段名", "列名", "英文名", "英文名称", "字段代码", "字段编码")),
    "data_type": frozenset(("type", "datatype", "fieldtype", "columntype", "类型", "字段类型", "数据类型", "物理类型")),
    "description": frozenset(("description", "meaning", "aiunderstanding", "businessmeaning", "datadefinition", "fielddescription", "comment", "columncomment", "字段含义", "字段定义", "定义", "含义", "字段说明", "字段描述", "字段中文名", "字段中文名称", "中文名", "中文名称", "说明", "解释", "数据定义", "业务含义", "字段注释", "注释", "备注")),
    "code_values": frozenset(("codevalues", "codes", "enum", "enumvalues", "codeexplanation", "代码枚举", "枚举", "枚举值", "枚举说明", "代码", "码值", "值域", "字段取值", "代码说明", "代码含义", "代码释义", "代码定义", "取值范围")),
    "nullable": frozenset(("nullable", "allownull", "isnullable", "可否为空", "允许为空", "允许空", "是否为空", "可空")),
    "default_value": frozenset(("default", "defaultvalue", "默认", "默认值")),
    "primary_key": frozenset(("primarykey", "pk", "主键", "主键序号")),
    "length": frozenset(("length", "字段长度", "长度")),
    "precision": frozenset(("precision", "精度")),
    "scale": frozenset(("scale", "小数位", "小数位数")),
    "byte_length": frozenset(("bytes", "占用字节", "占用字节数")),
    "virtual": frozenset(("virtual", "是否虚拟", "虚拟")),
    "version": frozenset(("version", "版本", "数据版本")),
    "change_type": frozenset(("change", "changetype", "变更", "变更属性", "变化类型")),
    "row_count": frozenset(("rowcount", "行数", "记录数")),
    "constraint_name": frozenset(("constraintname", "主键名称", "索引名称", "约束名称")),
    "constraint_type": frozenset(("constrainttype", "主键类型", "索引类型", "约束类型")),
    "constraint_columns": frozenset(("columns", "主键字段", "索引字段", "约束字段")),
}

GENERIC_NAMES = frozenset(("dictionary", "dict", "schema", "data", "fields", "columns", "metadata", "sheet", "workbook"))
IDENTIFIER_PRIORITY = {
    "table_name": ("表英文名称", "表英文名", "英文表名", "物理表名", "tablename", "table", "表名"),
    "field_name": ("字段英文名称", "字段英文名", "物理字段名", "字段代码", "字段编码", "fieldcode", "columncode", "英文名称", "英文名", "fieldname", "columnname", "字段名"),
}


def normalize(value: str) -> str:
    return re.sub(r"[\s_\-:：/\\|()（）\[\]【】.,，。;；]+", "", value).lower()


def canonical(value: str) -> str:
    key = normalize(value)
    return next((name for name, aliases in ALIASES.items() if key in aliases), "")


def preferred_identifier(pairs: Tuple[Tuple[str, str], ...], name: str) -> str:
    matches = tuple((key, value) for key, value in pairs if canonical(key) == name)
    if not matches:
        return ""
    priority = IDENTIFIER_PRIORITY[name]
    match = min(matches, key=lambda pair: priority.index(normalize(pair[0])) if normalize(pair[0]) in priority else len(priority))
    return match[1]


def is_header(values: Tuple[str, ...]) -> bool:
    keys = frozenset(canonical(value) for value in values) - {""}
    if "field_name" in keys:
        return len(keys) >= 2 or sum(bool(value) for value in values) == 1
    if "constraint_name" in keys and bool(keys & {"constraint_type", "constraint_columns"}):
        return True
    return (
        "table_name" in keys and bool(keys & {"table_description", "description"})
        and all(canonical(value) for value in values if value)
    )


def _metadata_pair(value: str) -> Optional[Tuple[str, str]]:
    parts = re.split(r"[:：]", value, maxsplit=1)
    if len(parts) != 2 or not parts[1].strip():
        return None
    key = canonical(parts[0])
    return (key, parts[1].strip()) if key in {"table_name", "table_description"} else None


def table_metadata(values: Tuple[str, ...]) -> Dict[str, str]:
    nonempty = tuple(value for value in values if value)
    if not nonempty:
        return {}
    first = canonical(re.split(r"[:：]", nonempty[0], maxsplit=1)[0])
    if first not in {"table_name", "table_description"}:
        return {}
    inline = tuple(pair for pair in (_metadata_pair(value) for value in nonempty) if pair)
    adjacent = tuple(
        (canonical(value), nonempty[index + 1])
        for index, value in enumerate(nonempty[:-1])
        if canonical(value) in {"table_name", "table_description"}
        and not canonical(nonempty[index + 1]) and not _metadata_pair(nonempty[index + 1])
    )
    return dict((*adjacent, *inline))


def inferred_table(sheet_name: str, source_name: str) -> str:
    for value in (sheet_name, Path(source_name).stem):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.$]{0,127}", value):
            continue
        if normalize(value) in GENERIC_NAMES or re.fullmatch(r"sheet\d*", value, re.IGNORECASE):
            continue
        return value
    return ""
