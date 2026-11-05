"""Metadata and bounded previews over the Hub's 50-row read-only SQL interface."""
from __future__ import annotations

from datetime import datetime
import hashlib

from hub_database import DatabaseAccess, HubDatabaseError, ROW_LIMIT

MAX_METADATA_ROWS = 100_000
PREVIEW_ROWS = 10
PREVIEW_COLUMNS = 128
PREVIEW_VALUE_CHARS = 1_000
EXPLORATION_TABLES = 50
EXPLORATION_COLUMNS = 256


def _literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _identifier(value: str, dialect: str) -> str:
    mark = "`" if dialect == "mysql" else '"'
    return mark + str(value).replace(mark, mark + mark) + mark


def _qualified(target: DatabaseAccess, table: dict) -> str:
    parts = (table.get("schema"), table["table_name"])
    return ".".join(_identifier(part, target.db_type) for part in parts if part)


def _pages(target: DatabaseAccess, sql: str) -> tuple:
    rows = ()
    for offset in range(0, MAX_METADATA_ROWS, ROW_LIMIT):
        page = target.query(f"{sql} LIMIT {ROW_LIMIT} OFFSET {offset}")
        rows = (*rows, *page["rows"])
        if len(page["rows"]) < ROW_LIMIT:
            return rows
    raise HubDatabaseError("数据库元数据超过本次读取上限，未生成不完整快照；请缩小 Hub 数据库授权范围。")


def _table_statement(target: DatabaseAccess) -> str:
    if target.db_type == "sqlite":
        statement = "SELECT name AS table_name, '' AS schema_name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    else:
        where = ("table_schema NOT IN ('pg_catalog','information_schema')" if target.db_type == "postgresql"
                 else "table_schema = DATABASE()")
        statement = f"SELECT table_name, table_schema AS schema_name FROM information_schema.tables WHERE table_type='BASE TABLE' AND {where} ORDER BY table_schema, table_name"
    return statement


def _table_targets(target: DatabaseAccess, limit=None) -> tuple:
    statement = _table_statement(target)
    rows = _pages(target, statement) if limit is None else target.query(f"{statement} LIMIT {limit}", limit)["rows"]
    return tuple({"table_name": str(row["table_name"]), "schema": str(row.get("schema_name") or ""),
                  "name": ".".join(str(part) for part in (row.get("schema_name"), row["table_name"]) if part),
                  "comment": ""} for row in rows)


def _columns(target: DatabaseAccess, table: dict, limit=None) -> list:
    name, schema = _literal(table["table_name"]), _literal(table["schema"])
    if target.db_type == "sqlite":
        statement = f'SELECT name AS column_name,type AS data_type,"notnull" AS not_null,pk AS is_pk,dflt_value AS column_default FROM pragma_table_info({name}) ORDER BY cid'
    else:
        statement = ("SELECT c.column_name,c.data_type,c.is_nullable,c.column_default,c.character_maximum_length,"
                     "c.numeric_precision,c.numeric_scale,"
                     "CASE WHEN EXISTS (SELECT 1 FROM information_schema.table_constraints tc "
                     "JOIN information_schema.key_column_usage k ON tc.constraint_name=k.constraint_name "
                     "AND tc.table_schema=k.table_schema AND tc.table_name=k.table_name "
                     "WHERE tc.constraint_type='PRIMARY KEY' AND k.table_schema=c.table_schema "
                     "AND k.table_name=c.table_name AND k.column_name=c.column_name) THEN 1 ELSE 0 END AS is_pk "
                     f"FROM information_schema.columns c WHERE c.table_name={name} AND c.table_schema={schema} ORDER BY c.ordinal_position")
    rows = _pages(target, statement) if limit is None else target.query(f"{statement} LIMIT {limit}", limit)["rows"]
    return [{"name": str(row["column_name"]), "type": _physical_type(row),
             "nullable": not bool(row.get("not_null")) if target.db_type == "sqlite" else row.get("is_nullable") == "YES",
             "is_pk": bool(row.get("is_pk")), "comment": "", "default": row.get("column_default"),
             "length": row.get("character_maximum_length"), "numeric_precision": row.get("numeric_precision"),
             "numeric_scale": row.get("numeric_scale")} for row in rows]


def verification_metadata(target: DatabaseAccess) -> dict:
    """Count visible tables, then inspect at most one table and one field page."""
    count_sql = f"SELECT COUNT(*) AS table_count FROM ({_table_statement(target)}) AS hub_visible_tables"
    counted = target.query(count_sql, 1)
    count = _metadata_integer(counted["rows"][0].get("table_count")) if counted["rows"] else None
    if count is None or count < 0:
        raise HubDatabaseError("Hub 元数据计数结果无效。")
    tables = _table_targets(target, ROW_LIMIT)
    table = tables[0] if tables else None
    columns = _columns(target, table, ROW_LIMIT) if table else []
    if count < len(tables) or (count and not table) or (table and not columns):
        raise HubDatabaseError("Hub 表目录或字段信息不完整，暂不能验证业务查询。")
    return {"table_count": count, "scanned_table_count": len(tables), "table": table, "columns": columns,
            "trace_id": counted.get("trace_id", "")}


def verification_query(target: DatabaseAccess, metadata: dict) -> dict:
    column = _identifier(metadata["columns"][0]["name"], target.db_type)
    return target.query(f"SELECT {column} FROM {_qualified(target, metadata['table'])} LIMIT 1", 1)


def _metadata_integer(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _physical_type(column: dict) -> str:
    """Encode measured sizes in the type carried by existing knowledge snapshots."""
    raw = str(column.get("data_type") or "")
    base = raw.strip().lower()
    aliases = {"character varying": "varchar", "character": "char"}
    character = aliases.get(base, base)
    length = _metadata_integer(column.get("character_maximum_length"))
    if character in {"varchar", "char", "nvarchar", "nchar", "binary", "varbinary"} and length is not None and length > 0:
        return f"{character}({length})"
    precision = _metadata_integer(column.get("numeric_precision"))
    scale = _metadata_integer(column.get("numeric_scale"))
    if base in {"numeric", "decimal"} and precision is not None and precision > 0 and scale is not None:
        return f"{base}({precision},{scale})"
    return raw


def _foreign_keys(target: DatabaseAccess, table: dict) -> list:
    if target.db_type == "sqlite":
        sql = (f'SELECT id,seq,"table" AS referred_table,"from" AS source_column,"to" AS target_column '
               f'FROM pragma_foreign_key_list({_literal(table["table_name"])}) ORDER BY id,seq')
        rows = _pages(target, sql)
        groups = tuple(dict.fromkeys(row["id"] for row in rows))
        return [{"name": "", "columns": [row["source_column"] for row in rows if row["id"] == group],
                 "referred_table": next(row["referred_table"] for row in rows if row["id"] == group),
                 "referred_schema": "", "referred_columns": [row["target_column"] for row in rows if row["id"] == group]}
                for group in groups]
    # Constraint scope must include the schema so equal names across schemas never merge.
    sql = ("SELECT kcu.constraint_name,kcu.column_name,pk.table_schema AS referred_schema,"
           "pk.table_name AS referred_table,pk.column_name AS referred_column "
           "FROM information_schema.referential_constraints rc JOIN information_schema.key_column_usage kcu "
           "ON rc.constraint_name=kcu.constraint_name AND rc.constraint_schema=kcu.constraint_schema "
           "JOIN information_schema.key_column_usage pk ON rc.unique_constraint_name=pk.constraint_name "
           "AND rc.unique_constraint_schema=pk.constraint_schema "
           "AND pk.ordinal_position=kcu.position_in_unique_constraint "
           f"WHERE kcu.table_schema={_literal(table['schema'])} "
           f"AND kcu.table_name={_literal(table['table_name'])} ORDER BY kcu.constraint_name,kcu.ordinal_position")
    # MySQL lacks constraint_column_usage. Its key_column_usage exposes the target directly.
    if target.db_type == "mysql":
        sql = ("SELECT constraint_name,column_name,referenced_table_schema AS referred_schema,"
               "referenced_table_name AS referred_table,referenced_column_name AS referred_column "
               "FROM information_schema.key_column_usage "
               f"WHERE table_schema={_literal(table['schema'])} AND table_name={_literal(table['table_name'])} "
               "AND referenced_table_name IS NOT NULL ORDER BY constraint_name,ordinal_position")
    rows = _pages(target, sql)
    names = tuple(dict.fromkeys(row["constraint_name"] for row in rows))
    return [{"name": name, "columns": [row["column_name"] for row in rows if row["constraint_name"] == name],
             "referred_table": next(row["referred_table"] for row in rows if row["constraint_name"] == name),
             "referred_schema": next(row["referred_schema"] for row in rows if row["constraint_name"] == name),
             "referred_columns": [row["referred_column"] for row in rows if row["constraint_name"] == name]}
            for name in names]


def table_metadata(target: DatabaseAccess, targets=None) -> tuple:
    return tuple({**table, "columns": _columns(target, table), "foreign_keys": _foreign_keys(target, table),
                  "unique_constraints": [], "indexes": [], "indexes_inspected": False}
                 for table in (_table_targets(target) if targets is None else targets))


def connection_probe(target: DatabaseAccess) -> dict:
    targets = _table_targets(target)
    if not targets:
        return {"success": True, "query_ok": False, "metadata_readable": True, "table_count": 0,
                "message": "Hub 数据库连接正常，但没有可读取的表，尚未验证业务取数。"}
    first = targets[0]
    columns = _columns(target, first)
    if not columns:
        raise HubDatabaseError("Hub 表结构未返回字段，尚不能验证业务取数。")
    selected = _identifier(columns[0]["name"], target.db_type)
    target.query(f"SELECT {selected} FROM {_qualified(target, first)} LIMIT 1", 1)
    return {"success": True, "query_ok": True, "metadata_readable": True, "table_count": len(targets),
            "message": "Hub 数据库连接、结构与受限业务取数验证通过；每次查询最多返回 50 行。"}


def _context(target: DatabaseAccess, tables: tuple) -> str:
    lines = tuple(f"- {table['name']}: " + ", ".join(f"{column['name']} {column['type']}" for column in table["columns"])
                  for table in tables)
    return "\n".join(("# Hub 数据库实际结构", f"- 数据源: {target.label}",
                       "- 查询经 Hub 只读执行，每次最多 50 行；未执行逐表全量统计。", *lines))


def _relationships(tables: tuple) -> list:
    relations = tuple((table, foreign) for table in tables for foreign in table["foreign_keys"])
    return [{"id": f"hub_relation_{index}", "source_table_id": table["name"],
             "target_table_id": ".".join(part for part in (foreign["referred_schema"], foreign["referred_table"]) if part),
             "source_columns": foreign["columns"], "target_columns": foreign["referred_columns"],
             "name": foreign["name"]} for index, (table, foreign) in enumerate(relations)]


def build_snapshot(target: DatabaseAccess) -> dict:
    tables = table_metadata(target)
    relationships = _relationships(tables)
    return {"source_label": target.label, "database": target.database or target.label,
            "db_type": target.db_type, "hub_resource_id": target.resource_id,
            "table_count": len(tables), "loaded_table_count": len(tables),
            "column_count": sum(len(table["columns"]) for table in tables),
            "relationship_count": len(relationships), "tables": list(tables), "relationships": relationships,
            "domain_groups": [], "truncated": False, "large_graph": len(tables) >= 100,
            "metadata_strategy": "hub_paginated_metadata", "context_text": _context(target, tables),
            "summary": f"{target.label} 共 {len(tables)} 张表，结构经 Hub 分页读取。",
            "refreshed_at": datetime.now().isoformat(timespec="seconds")}


def build_graph(target: DatabaseAccess) -> dict:
    snapshot = build_snapshot(target)
    return {**snapshot, "tables": [{**table, "id": table["name"], "display_name": table["name"],
                                    "column_count": len(table["columns"]), "row_count": None}
                                   for table in snapshot["tables"]],
            "total_table_count": snapshot["table_count"], "render_limit_hint": 120}


def find_tables(target: DatabaseAccess, query: str, known_table_names) -> list:
    folded = str(query or "").casefold()
    known = {str(name).casefold() for name in known_table_names}
    return [{"id": table["name"], "table_name": table["table_name"], "schema": table["schema"],
             "display_name": table["name"], "comment": "", "business_table_name": "",
             "match_sources": ["Hub 实际物理表名"]} for table in _table_targets(target)
            if folded in table["name"].casefold() or table["name"].casefold() in known
            or table["table_name"].casefold() in known][:20]


def _verified_table(target: DatabaseAccess, table_id: str) -> dict:
    table = next((item for item in _table_targets(target) if item["name"] == table_id), None)
    if table is None:
        raise LookupError("当前 Hub 数据库中未找到该表，请刷新后重试。")
    return {**table, "columns": _columns(target, table)}


def preview_table(target: DatabaseAccess, table_id: str, source_id: str) -> dict:
    table = _verified_table(target, table_id)
    result = target.query(f"SELECT * FROM {_qualified(target, table)} LIMIT {PREVIEW_ROWS}", PREVIEW_ROWS)
    if result["rows"] and not result["columns_complete"]:
        raise HubDatabaseError("Hub 样例字段信息不完整，请重新读取结构后重试。")
    columns = result["columns"] if result["columns_complete"] else [column["name"] for column in table["columns"]]
    return {"source_id": source_id, "source_label": target.label, "table_id": table_id,
            "display_name": table_id, "columns": columns[:PREVIEW_COLUMNS],
            "rows": [{column: _preview_value(row.get(column)) for column in columns[:PREVIEW_COLUMNS]}
                     for row in result["rows"]], "row_limit": PREVIEW_ROWS}


def _preview_value(value):
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    return text if len(text) <= PREVIEW_VALUE_CHARS else text[:PREVIEW_VALUE_CHARS] + "…"


def _profile(values: tuple) -> dict:
    present = tuple(value for value in values if value is not None)
    distinct = {hashlib.sha256(repr(value).encode()).digest() for value in present}
    kinds = {"boolean" if isinstance(value, bool) else "number" if isinstance(value, (int, float))
             else "text" for value in present}
    return {"null_count": len(values) - len(present), "distinct_count": len(distinct),
            "value_kinds": sorted(kinds), "sample_unique": bool(values and len(present) == len(values) == len(distinct))}


def _sample(target: DatabaseAccess, table: dict, limit: int, profile: bool) -> dict:
    columns = table["columns"][:EXPLORATION_COLUMNS] if profile else table["columns"]
    if not columns:
        return {**table, "sample_rows": 0, "sample_state": "not_applicable", "sample_error": ""}
    selected = ", ".join(_identifier(column["name"], target.db_type) for column in columns) if profile else _identifier(columns[0]["name"], target.db_type)
    try:
        result = target.query(f"SELECT {selected} FROM {_qualified(target, table)} LIMIT {limit}", limit)
        expected = [column["name"] for column in columns] if profile else [columns[0]["name"]]
        if any(any(name not in row for name in expected) for row in result["rows"]):
            raise HubDatabaseError("样本字段信息不完整。")
    except HubDatabaseError:
        return {**table, "sample_rows": 0, "sample_state": "unavailable",
                "sample_error": "无法读取受限样本，已保留实际结构。", "profile_error": "受限样本读取失败。"}
    profiles = [{**column, "profile": _profile(tuple(row.get(column["name"]) for row in result["rows"]))} for column in columns]
    return {**table, "columns": profiles if profile else table["columns"], "sample_rows": result["row_count"],
            "sample_state": "read" if result["rows"] else "empty", "sample_error": "", "profile_error": "",
            "columns_truncated": len(columns) < len(table["columns"])}


def _sample_limit(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= PREVIEW_ROWS:
        raise ValueError("样本行数必须介于 1 和 10 之间。")
    return value


def explore(target: DatabaseAccess, source_id: str, sample_row_limit: int) -> dict:
    limit = _sample_limit(sample_row_limit)
    targets = _table_targets(target)
    tables = table_metadata(target, targets[:EXPLORATION_TABLES])
    return {"source_id": source_id, "source_label": target.label, "tables_available": len(targets),
            "table_limit": EXPLORATION_TABLES, "sample_row_limit": limit,
            "tables": [_sample(target, table, limit, True) for table in tables[:EXPLORATION_TABLES]]}


def full_sync_tables(target: DatabaseAccess, sample_row_limit: int):
    limit = _sample_limit(sample_row_limit)
    tables = table_metadata(target)
    return (tuple(_sample(target, table, limit, False) for table in tables), len(tables))
