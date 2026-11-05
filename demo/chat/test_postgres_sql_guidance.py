import ast
from pathlib import Path

import pytest

from postgres_sql_guidance import build_postgres_sql_guidance


@pytest.mark.parametrize("db_type", ["postgresql", "postgres", "PostgreSQL", " postgresql "])
def test_postgres_guidance_covers_query_failures_in_chinese(db_type):
    guidance = build_postgres_sql_guidance(db_type)

    for concept in ("PostgreSQL", "别名", "DISTINCT", "OVER", "PARTITION BY", "NULL", "GROUP BY", "粒度", "窗口帧"):
        assert concept in guidance
    assert len(guidance) <= 1400


def test_postgres_guidance_covers_query_failures_in_english():
    guidance = build_postgres_sql_guidance("postgresql", "en")

    for concept in ("PostgreSQL", "alias", "DISTINCT", "OVER", "PARTITION BY", "NULL", "GROUP BY", "grain", "frame"):
        assert concept in guidance
    assert len(guidance) <= 1400


@pytest.mark.parametrize("db_type", ["mysql", "sqlite", "maxcompute", "", None, "postgresql; DROP TABLE x"])
def test_other_database_types_receive_no_postgres_guidance(db_type):
    assert build_postgres_sql_guidance(db_type) == ""


def test_unknown_language_uses_chinese_guidance():
    assert build_postgres_sql_guidance("postgresql", "unknown") == build_postgres_sql_guidance("postgresql")


def _analysis_dialect_contexts(sources, language):
    """Execute the actual source-selection prelude without invoking the model."""
    tree = ast.parse(Path(__file__).with_name("backend.py").read_text())
    bot = next(node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "bot_stream")
    start = next(i for i, node in enumerate(bot.body) if isinstance(node, ast.Assign) and any(
        isinstance(target, ast.Name) and target.id == "active_sources" for target in node.targets
    ))
    end = next(i for i, node in enumerate(bot.body[start:], start) if isinstance(node, ast.Assign) and any(
        isinstance(target, ast.Name) and target.id == "database_source_prompt" for target in node.targets
    ))
    scope = {
        "normalized_selected_sources": sources,
        "analysis_language": language,
        "build_postgres_sql_guidance": build_postgres_sql_guidance,
        "build_sql_dialect_guidance": lambda config: "MaxCompute guidance",
        "_database_discovery_context": lambda sources, language: None,
    }
    exec(compile(ast.fix_missing_locations(ast.Module(body=bot.body[start:end], type_ignores=[])), "backend.py", "exec"), scope)
    return scope["dialect_contexts"]


def test_analysis_adds_postgres_guidance_once_for_selected_source():
    sources = [
        {"db_type": "postgresql", "config": {"database": "a"}},
        {"db_type": "postgresql", "config": {"database": "b"}},
        {"db_type": "maxcompute", "config": {}},
    ]

    contexts = _analysis_dialect_contexts(sources, "en")

    assert sum("DISTINCT aggregate windows" in item["content"] for item in contexts) == 1
    assert any(item["content"] == "MaxCompute guidance" for item in contexts)
    assert all(item["role"] == "system" for item in contexts)


def test_analysis_does_not_add_postgres_guidance_for_other_sources():
    contexts = _analysis_dialect_contexts([{"db_type": "sqlite", "config": {}}], "zh-CN")

    assert contexts == ()
