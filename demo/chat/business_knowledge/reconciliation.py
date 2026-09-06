"""Compare bounded live database facts with imported business schema knowledge.

This module deliberately only creates *proposals*.  Applying a proposal is
handled by :mod:`business_knowledge.store` after a user confirms it.
"""

from collections import defaultdict
from hashlib import sha256
import re
from typing import Any, Dict, Iterable, Mapping, Sequence, Tuple


_IDENTIFIER = re.compile(r"[^0-9a-zA-Z_\u3400-\u9fff]+")
_TYPE_SPACES = re.compile(r"\s+")
_TYPE_ALIASES = {
    "character varying": "varchar",
    "varchar2": "varchar",
    "nvarchar2": "nvarchar",
    "numeric": "decimal",
    "int4": "integer",
    "int8": "bigint",
    "float8": "double precision",
    "datetime2": "datetime",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _identifier(value: Any) -> str:
    return _IDENTIFIER.sub("", _text(value)).casefold()


def _table_keys(value: Any) -> Tuple[str, ...]:
    normalized = _identifier(value)
    bare = _identifier(_text(value).rsplit(".", 1)[-1])
    return tuple(dict.fromkeys(item for item in (normalized, bare) if item))


def _type(value: Any) -> str:
    normalized = _TYPE_SPACES.sub(" ", _text(value).casefold())
    for source, target in _TYPE_ALIASES.items():
        if normalized == source or normalized.startswith(source + "("):
            return target + normalized[len(source):]
    return normalized


def _finding_id(category: str, table_name: str, field_name: str) -> str:
    digest = sha256((category + "\x1f" + table_name + "\x1f" + field_name).encode("utf-8")).hexdigest()[:16]
    return f"{category}:{digest}"


def _finding(
    category: str, severity: str, table_name: str, field_name: str, detail: str,
    action: str = "", observation: Mapping[str, Any] = None,
) -> Dict[str, Any]:
    return {
        "id": _finding_id(category, table_name, field_name),
        "category": category,
        "severity": severity,
        "table_name": table_name,
        "field_name": field_name,
        "detail": detail,
        "action": action,
        "observation": dict(observation or {}),
    }


def _knowledge_by_table(entries: Iterable[Mapping[str, Any]]) -> Tuple[Dict[str, Tuple[dict, ...]], Tuple[str, ...]]:
    grouped: Dict[str, list] = defaultdict(list)
    names: Dict[str, str] = {}
    for raw in entries:
        if not isinstance(raw, Mapping):
            continue
        table_name = _text(raw.get("table_name"))
        if not table_name:
            continue
        fact = {
            "table_name": table_name,
            "field_name": _text(raw.get("field_name")),
            "data_type": _text(raw.get("data_type")),
            "description": _text(raw.get("description")),
            "kind": _text(raw.get("kind")),
        }
        for key in _table_keys(table_name):
            grouped[key].append(fact)
            names[key] = table_name
    return {key: tuple(value) for key, value in grouped.items()}, tuple(dict.fromkeys(names.values()))


def _field_matches(entries: Sequence[Mapping[str, Any]], field_name: str) -> Tuple[dict, ...]:
    key = _identifier(field_name)
    return tuple(entry for entry in entries if key and _identifier(entry.get("field_name")) == key)


def _observation(table: Mapping[str, Any], column: Mapping[str, Any] = None) -> Dict[str, Any]:
    if column is None:
        return {
            "kind": "table", "table_name": _text(table.get("name") or table.get("table_name")),
            "description": _text(table.get("comment")), "sample_rows": int(table.get("sample_rows") or 0),
        }
    profile = column.get("profile") if isinstance(column.get("profile"), Mapping) else {}
    return {
        "kind": "field", "table_name": _text(table.get("name") or table.get("table_name")),
        "field_name": _text(column.get("name")), "data_type": _text(column.get("type")),
        "description": _text(column.get("comment")), "nullable": bool(column.get("nullable", True)),
        "is_pk": bool(column.get("is_pk", False)), "sample_rows": int(table.get("sample_rows") or 0),
        "null_count": int(profile.get("null_count") or 0), "distinct_count": int(profile.get("distinct_count") or 0),
    }


def _live_table_keys(table: Mapping[str, Any]) -> Tuple[str, ...]:
    return tuple(dict.fromkeys((*_table_keys(table.get("name")), *_table_keys(table.get("table_name")))))


def build_reconciliation_report(
    source_id: str, source_label: str, live_tables: Iterable[Mapping[str, Any]],
    knowledge_entries: Iterable[Mapping[str, Any]], table_limit: int, tables_available: int,
) -> Dict[str, Any]:
    """Produce factual correction proposals and clearly marked review-only findings.

    Live inputs contain metadata and aggregate sample statistics only; values from
    database rows are never included in the returned report.
    """
    tables = tuple(item for item in live_tables if isinstance(item, Mapping))
    knowledge, knowledge_names = _knowledge_by_table(knowledge_entries)
    findings = []
    matched_knowledge_keys = set()

    for table in tables:
        table_name = _text(table.get("name") or table.get("table_name"))
        if not table_name:
            continue
        keys = _live_table_keys(table)
        table_facts = tuple(
            item for key in keys for item in knowledge.get(key, ())
        )
        table_facts = tuple({(item["table_name"], item["field_name"], item["data_type"], item["description"]): item for item in table_facts}.values())
        matched_knowledge_keys.update(key for key in keys if key in knowledge)
        if not table_facts:
            findings.append(_finding(
                "live_table_missing_in_knowledge", "info", table_name, "",
                "当前连接数据库存在该表，但离线业务知识库没有对应表结构记录。",
                "append_observation", _observation(table),
            ))
        if bool(table.get("columns_truncated")):
            findings.append(_finding(
                "columns_truncated", "warning", table_name, "",
                "该表字段数超过本次探查上限，报告中的字段差异不是完整清单；请缩小范围后复核。",
            ))
        if _text(table.get("profile_error")):
            findings.append(_finding(
                "sample_profile_unavailable", "warning", table_name, "",
                "未能读取该表的受限样本统计，当前报告只包含可读取的结构元数据。",
            ))
        for foreign_key in tuple(item for item in table.get("foreign_keys", ()) if isinstance(item, Mapping)):
            source_columns = "、".join(_text(item) for item in foreign_key.get("columns", ()) if _text(item)) or "未知字段"
            target_table = _text(foreign_key.get("referred_table")) or "未知表"
            target_columns = "、".join(_text(item) for item in foreign_key.get("referred_columns", ()) if _text(item)) or "未知字段"
            findings.append(_finding(
                "foreign_key_observed", "info", table_name, source_columns,
                "数据库元数据声明外键关系：{}.{} → {}.{}；取数关联前仍需核对业务口径。".format(
                    table_name, source_columns, target_table, target_columns,
                ),
            ))

        columns = tuple(item for item in table.get("columns", ()) if isinstance(item, Mapping))
        for column in columns:
            field_name = _text(column.get("name"))
            if not field_name:
                continue
            field_facts = _field_matches(table_facts, field_name)
            observed = _observation(table, column)
            if not field_facts:
                findings.append(_finding(
                    "live_field_missing_in_knowledge", "info", table_name, field_name,
                    "当前连接数据库存在该字段，但离线业务知识库没有对应字段记录。",
                    "append_observation", observed,
                ))
            else:
                documented_types = tuple(dict.fromkeys(
                    _text(item.get("data_type")) for item in field_facts if _text(item.get("data_type"))
                ))
                actual_type = _text(column.get("type"))
                if documented_types and actual_type and all(_type(value) != _type(actual_type) for value in documented_types):
                    findings.append(_finding(
                        "data_type_mismatch", "warning", table_name, field_name,
                        "离线知识库记录的数据类型为 {}，当前数据库元数据为 {}。请以当前库元数据复核后续取数与转换规则。".format(
                            "、".join(documented_types[:3]), actual_type,
                        ),
                        "append_observation", observed,
                    ))

            profile = column.get("profile") if isinstance(column.get("profile"), Mapping) else {}
            sample_rows = int(table.get("sample_rows") or 0)
            null_count = int(profile.get("null_count") or 0)
            if sample_rows >= 20 and null_count / sample_rows >= 0.5:
                findings.append(_finding(
                    "high_null_rate", "warning", table_name, field_name,
                    "在 {} 行受限样本中，该字段空值为 {} 行（{:.0%}）；这是数据质量提示，不会自动改写业务定义。".format(
                        sample_rows, null_count, null_count / sample_rows,
                    ),
                ))
            if bool(column.get("is_pk")) and sample_rows and null_count:
                findings.append(_finding(
                    "primary_key_null_sample", "error", table_name, field_name,
                    "该字段被数据库声明为主键，但在 {} 行受限样本中出现 {} 个空值；请检查视图定义、同步异常或元数据一致性。".format(
                        sample_rows, null_count,
                    ),
                ))
            if sample_rows >= 20 and bool(profile.get("sample_unique")) and not bool(column.get("is_pk")):
                findings.append(_finding(
                    "candidate_key_sample", "info", table_name, field_name,
                    "该字段在 {} 行受限样本中非空且值均不重复，可作为候选业务键线索；样本结果不能证明全表唯一。".format(sample_rows),
                ))

        live_field_keys = {_identifier(column.get("name")) for column in columns}
        for fact in table_facts:
            field_name = _text(fact.get("field_name"))
            if field_name and _identifier(field_name) not in live_field_keys:
                findings.append(_finding(
                    "knowledge_field_not_found", "warning", table_name, field_name,
                    "离线知识库记录该字段，但本次连接数据库的同名表中未发现它；可能是版本、权限或表匹配范围差异，需人工核对。",
                ))

    live_keys = {key for table in tables for key in _live_table_keys(table)}
    for name in knowledge_names:
        if any(key in live_keys for key in _table_keys(name)):
            continue
        findings.append(_finding(
            "knowledge_table_not_found", "warning", name, "",
            "离线知识库记录该表，但本次连接数据库中未发现同名表；不会自动删除该知识。",
        ))

    deduplicated = tuple({item["id"]: item for item in findings}.values())
    severity_counts = {level: sum(item["severity"] == level for item in deduplicated) for level in ("error", "warning", "info")}
    applyable = sum(item["action"] == "append_observation" for item in deduplicated)
    return {
        "source_id": _text(source_id), "source_label": _text(source_label),
        "scope": {
            "tables_available": max(0, int(tables_available)), "tables_examined": len(tables),
            "table_limit": max(1, int(table_limit)), "truncated": int(tables_available) > len(tables),
        },
        "summary": {"findings": len(deduplicated), "applyable": applyable, **severity_counts},
        "findings": list(deduplicated),
    }
