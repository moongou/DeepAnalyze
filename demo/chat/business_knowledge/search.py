"""Offline Chinese bigrams, SQL identifiers and safe FTS5 ranked retrieval."""

import re
import sqlite3
from typing import Optional, Tuple


MAX_QUERY_CHARS = 1000
MAX_QUERY_TERMS = 64
MAX_SEARCH_LIMIT = 50
_WORDS = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]+")
_ASCII = re.compile(r"^[a-z0-9_]+$")
_HIT_SELECT = """
SELECT e.*, d.namespace, d.source_path, d.status AS document_status,
       d.revision AS document_revision,
       (d.status <> 'ready' AND d.revision > 0) AS retained_previous_version
FROM entry_fts JOIN entries e ON e.id = entry_fts.rowid
JOIN documents d ON d.id = e.document_id
WHERE entry_fts MATCH ? AND entry_fts.rank MATCH 'bm25(4.0, 8.0, 1.0)'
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


def retrieve(connection: sqlite3.Connection, expression: str, limit: int, namespace: Optional[str]) -> list:
    if not expression:
        return []
    namespace_sql = " AND d.namespace = ?" if namespace is not None else ""
    parameters = (expression, namespace, limit) if namespace is not None else (expression, limit)
    rows = connection.execute(
        _HIT_SELECT + namespace_sql + " ORDER BY entry_fts.rank LIMIT ?", parameters
    )
    return [dict(row) for row in rows]
