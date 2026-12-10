"""Offline Chinese bigrams, SQL identifiers and safe FTS5 ranked retrieval."""

import os
import re
import sqlite3
from typing import Optional, Tuple


MAX_QUERY_CHARS = 1000
MAX_QUERY_TERMS = 64
def _env_int(name: str, default: int) -> int:
    raw = str(os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


# 单次检索条数上限：默认 200，可用 DEEPANALYZE_KNOWLEDGE_SEARCH_LIMIT 调整。
MAX_SEARCH_LIMIT = _env_int("DEEPANALYZE_KNOWLEDGE_SEARCH_LIMIT", 200)
MAX_TABLE_NAME_QUERY_CHARS = 100
TABLE_NAME_PAGE_SIZE = 10
SEARCH_SCOPES = frozenset(("all", "table", "field", "meaning", "definition", "rule"))
_WORDS = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]+")
_ASCII = re.compile(r"^[a-z0-9_]+$")
_HIT_SELECT = """
SELECT e.*, d.namespace, d.source_path, d.status AS document_status,
       d.revision AS document_revision,
       (d.status <> 'ready' AND d.revision > 0) AS retained_previous_version,
       (SELECT count(DISTINCT lower(e2.field_name)) FROM entries e2
        WHERE e2.table_name = e.table_name AND e2.field_name <> '') AS table_field_total
FROM entry_fts JOIN entries e ON e.id = entry_fts.rowid
JOIN documents d ON d.id = e.document_id
WHERE entry_fts MATCH ? AND entry_fts.rank MATCH 'bm25(4.0, 8.0, 1.0)'
"""
_SCOPED_SELECT = """
SELECT * FROM (
    SELECT e.*, d.namespace, d.source_path, d.status AS document_status,
           d.revision AS document_revision,
           (d.status <> 'ready' AND d.revision > 0) AS retained_previous_version,
           (SELECT count(DISTINCT lower(e2.field_name)) FROM entries e2
            WHERE e2.table_name = e.table_name AND e2.field_name <> '') AS table_field_total,
           row_number() OVER (
               PARTITION BY {partition}
               ORDER BY CASE e.confidence WHEN 'explicit' THEN 0 WHEN 'database_observed' THEN 1 ELSE 2 END,
                        d.updated_at DESC, e.id DESC
           ) AS match_rank
    FROM entries e
    JOIN documents d ON d.id = e.document_id
    WHERE {condition}{namespace_sql}
)
WHERE match_rank = 1
ORDER BY table_name COLLATE NOCASE, field_name COLLATE NOCASE, id DESC
LIMIT ?
"""
_SCOPED_FILTERS = {
    "table": ("lower(e.table_name)", "e.table_name <> '' AND instr(lower(e.table_name), lower(?)) > 0"),
    "field": ("lower(e.table_name) || char(31) || lower(e.field_name)", "e.field_name <> '' AND instr(lower(e.field_name), lower(?)) > 0"),
    "meaning": ("lower(e.table_name) || char(31) || lower(e.field_name) || char(31) || lower(e.description)", "e.description <> '' AND instr(lower(e.description), lower(?)) > 0"),
    "definition": ("lower(e.table_name) || char(31) || lower(e.field_name)", "(instr(lower(e.data_type), lower(?)) > 0 OR instr(lower(e.code_values), lower(?)) > 0)"),
    "rule": ("e.id", "e.kind IN ('rule', 'business_rule') AND (instr(lower(e.title), lower(?)) > 0 OR instr(lower(e.text), lower(?)) > 0 OR instr(lower(e.description), lower(?)) > 0)"),
}
_SCOPED_QUERY_PARAMETER_COUNTS = {"table": 1, "field": 1, "meaning": 1, "definition": 2, "rule": 3}
_TABLE_NAME_FILTER = """
 WHERE e.table_name <> ''
   AND instr(lower(e.table_name), lower(?)) > 0
"""
_TABLE_SCHEMA_TABLES_SELECT = """
SELECT e.table_name, count(DISTINCT lower(e.field_name)) AS field_total
FROM entries e
"""
_TABLE_SCHEMA_TABLE_TOTAL_SELECT = """
SELECT count(*) FROM (
    SELECT e.table_name
    FROM entries e
"""
_TABLE_SCHEMA_FIELDS_SELECT = """
SELECT * FROM (
    SELECT e.*, d.namespace, d.source_path, d.status AS document_status,
           d.revision AS document_revision,
           (d.status <> 'ready' AND d.revision > 0) AS retained_previous_version,
           row_number() OVER (
               PARTITION BY lower(e.field_name)
               ORDER BY CASE e.confidence WHEN 'explicit' THEN 0 WHEN 'database_observed' THEN 1 ELSE 2 END,
                        d.updated_at DESC, e.id DESC
           ) AS field_rank
    FROM entries e
    JOIN documents d ON d.id = e.document_id
    WHERE e.table_name = ? AND e.field_name <> ''
)
WHERE field_rank = 1
ORDER BY field_name COLLATE NOCASE, id
"""


def _word_terms(word: str, indexing: bool) -> Tuple[str, ...]:
    if _ASCII.fullmatch(word):
        return (word, *tuple(part for part in word.split("_") if part))
    if len(word) == 1:
        return (word,)
    bigrams = tuple(word[index:index + 2] for index in range(len(word) - 1))
    characters = tuple(word) if indexing else ()
    return (word, *bigrams, *characters)


def terms(text: str, indexing: bool = True) -> Tuple[str, ...]:
    candidates = (
        token for word in _WORDS.findall(text.lower())
        for token in _word_terms(word, indexing)
    )
    return tuple(dict.fromkeys(candidates))


def index_terms(text: str) -> str:
    return " ".join(terms(text))


def match_expression(query: str) -> str:
    if not isinstance(query, str) or len(query) > MAX_QUERY_CHARS:
        raise ValueError("查询必须是最多 1000 个字符的文本。")
    tokens = terms(query, indexing=False)[:MAX_QUERY_TERMS]
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def validate_limit(limit: int, maximum: int = MAX_SEARCH_LIMIT) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= maximum:
        raise ValueError(f"查询条数必须介于 1 和 {maximum} 之间。")


def validate_scope(scope: str) -> str:
    if scope not in SEARCH_SCOPES:
        raise ValueError("检索目标无效。")
    return scope


def table_name_query(query: str) -> str:
    if not isinstance(query, str) or len(query) > MAX_TABLE_NAME_QUERY_CHARS:
        raise ValueError("数据表名查询必须是最多 100 个字符的文本。")
    normalized = query.strip()
    if not normalized:
        raise ValueError("请输入数据表名。")
    if any(ord(character) < 32 or ord(character) == 127 for character in normalized):
        raise ValueError("数据表名查询不能包含控制字符。")
    return normalized


def retrieve(connection: sqlite3.Connection, expression: str, limit: int, namespace: Optional[str]) -> list:
    if not expression:
        return []
    namespace_sql = " AND d.namespace = ?" if namespace is not None else ""
    parameters = (expression, namespace, limit) if namespace is not None else (expression, limit)
    rows = connection.execute(
        _HIT_SELECT + namespace_sql + " ORDER BY entry_fts.rank LIMIT ?", parameters
    )
    return [dict(row) for row in rows]


def retrieve_scoped(connection: sqlite3.Connection, query: str, scope: str, limit: int, namespace: Optional[str]) -> list:
    """Retrieve unique candidates using the user-selected, parameterized metadata field."""
    selected = validate_scope(scope)
    validate_limit(limit)
    if selected == "all":
        return retrieve(connection, match_expression(query), limit, namespace)
    partition, condition = _SCOPED_FILTERS[selected]
    namespace_sql = " AND d.namespace = ?" if namespace is not None else ""
    parameters = (
        *(query for _ in range(_SCOPED_QUERY_PARAMETER_COUNTS[selected])),
        *((namespace,) if namespace is not None else ()), limit,
    )
    rows = connection.execute(_SCOPED_SELECT.format(
        partition=partition, condition=condition, namespace_sql=namespace_sql,
    ), parameters)
    return [dict(row) for row in rows]


def table_name_page(connection: sqlite3.Connection, query: str, offset: int = 0) -> dict:
    """List matching table names in pages, without loading their field structures."""
    normalized = table_name_query(query)
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("数据表名分页偏移量必须是非负整数。")
    table_total = connection.execute(
        _TABLE_SCHEMA_TABLE_TOTAL_SELECT + _TABLE_NAME_FILTER + " AND e.field_name <> '' GROUP BY e.table_name)",
        (normalized,),
    ).fetchone()[0]
    table_rows = connection.execute(
        _TABLE_SCHEMA_TABLES_SELECT + _TABLE_NAME_FILTER + " AND e.field_name <> '' "
        + "GROUP BY e.table_name ORDER BY e.table_name COLLATE NOCASE LIMIT ? OFFSET ?",
        (normalized, TABLE_NAME_PAGE_SIZE, offset),
    )
    tables = [{"table_name": str(row["table_name"] or ""), "field_total": int(row["field_total"] or 0)} for row in table_rows]
    return {"table_total": table_total, "offset": offset, "limit": TABLE_NAME_PAGE_SIZE, "tables": tables}


def table_structure(connection: sqlite3.Connection, table_name: str) -> Optional[dict]:
    """Return all deduplicated fields for one exact, user-selected imported table."""
    normalized = table_name_query(table_name)
    field_total = connection.execute(
        "SELECT count(DISTINCT lower(e.field_name)) FROM entries e WHERE e.table_name=? AND e.field_name<>''",
        (normalized,),
    ).fetchone()[0]
    if not field_total:
        return None
    fields = [dict(row) for row in connection.execute(_TABLE_SCHEMA_FIELDS_SELECT, (normalized,))]
    return {"table_name": normalized, "field_total": int(field_total), "fields": fields}
