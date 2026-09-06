"""Database exploration findings reconcile safely with imported schema knowledge."""

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from business_knowledge.reconciliation import build_reconciliation_report  # noqa: E402
from business_knowledge.context import build_knowledge_context  # noqa: E402
from business_knowledge.store import KnowledgeStore  # noqa: E402


def test_report_separates_appendable_live_facts_from_manual_review_items():
    report = build_reconciliation_report(
        source_id="source-1",
        source_label="生产报关库",
        live_tables=(
            {
                "name": "CUSTOMS_DECL",
                "table_name": "CUSTOMS_DECL",
                "comment": "报关单表头",
                "sample_rows": 120,
                "columns": (
                    {"name": "DECL_ID", "type": "VARCHAR(24)", "nullable": False, "is_pk": True,
                     "comment": "申报编号", "profile": {"null_count": 0, "distinct_count": 120}},
                    {"name": "TRADE_MODE", "type": "VARCHAR(4)", "nullable": True, "is_pk": False,
                     "comment": "贸易方式", "profile": {"null_count": 80, "distinct_count": 3}},
                ),
                "foreign_keys": (),
            },
        ),
        knowledge_entries=(
            {"table_name": "CUSTOMS_DECL", "field_name": "DECL_ID", "data_type": "VARCHAR(18)",
             "description": "报关单编号", "kind": "field"},
            {"table_name": "CUSTOMS_DECL", "field_name": "OLD_FIELD", "data_type": "INTEGER",
             "description": "历史字段", "kind": "field"},
            {"table_name": "LEGACY_DECL", "field_name": "ID", "data_type": "INTEGER",
             "description": "旧表", "kind": "field"},
        ),
        table_limit=50,
        tables_available=1,
    )

    kinds = {item["category"] for item in report["findings"]}
    assert {"data_type_mismatch", "knowledge_field_not_found", "knowledge_table_not_found", "high_null_rate"}.issubset(kinds)
    additions = [item for item in report["findings"] if item["action"] == "append_observation"]
    assert {item["field_name"] for item in additions} == {"DECL_ID", "TRADE_MODE"}
    assert report["summary"]["applyable"] == 2
    assert report["scope"] == {"tables_available": 1, "tables_examined": 1, "table_limit": 50, "truncated": False}


def test_report_uses_schema_qualified_table_name_without_marking_it_missing():
    report = build_reconciliation_report(
        source_id="source-1", source_label="分析库",
        live_tables=({
            "name": "public.ORDER", "table_name": "ORDER", "comment": "", "sample_rows": 10,
            "columns": ({"name": "ORDER_ID", "type": "BIGINT", "nullable": False, "is_pk": True,
                         "comment": "", "profile": {"null_count": 0, "distinct_count": 10}},),
            "foreign_keys": (),
        },),
        knowledge_entries=({"table_name": "ORDER", "field_name": "ORDER_ID", "data_type": "BIGINT",
                            "description": "订单主键", "kind": "field"},),
        table_limit=50, tables_available=1,
    )

    assert not [item for item in report["findings"] if item["category"].startswith("knowledge_")]
    assert report["summary"]["applyable"] == 0


def test_confirmed_reconciliation_appends_observed_facts_without_replacing_imported_sources(tmp_path):
    store = KnowledgeStore(tmp_path / "knowledge")
    report = build_reconciliation_report(
        source_id="source-1", source_label="生产库",
        live_tables=({
            "name": "CUSTOMS_DECL", "table_name": "CUSTOMS_DECL", "comment": "报关单表头", "sample_rows": 20,
            "columns": ({"name": "DECL_ID", "type": "VARCHAR(24)", "nullable": False, "is_pk": True,
                         "comment": "申报编号", "profile": {"null_count": 0, "distinct_count": 20}},),
            "foreign_keys": (),
        },),
        knowledge_entries=({"table_name": "CUSTOMS_DECL", "field_name": "DECL_ID", "data_type": "VARCHAR(18)",
                            "description": "报关单编号", "kind": "field"},),
        table_limit=50, tables_available=1,
    )

    saved = store.create_reconciliation_run(report)
    mismatch = next(item for item in saved["findings"] if item["category"] == "data_type_mismatch")
    applied = store.apply_reconciliation_run(saved["id"], (mismatch["id"],))

    assert applied["applied"] == 1 and applied["status"] == "applied"
    observed = store.search("DECL_ID", limit=10)
    assert any(item["confidence"] == "database_observed" for item in observed)
    assert store.get_reconciliation_run(saved["id"])["status"] == "applied"
    assert store.apply_reconciliation_run(saved["id"], (mismatch["id"],))["applied"] == 0
    context = build_knowledge_context(store.root, "DECL_ID", max_items=2)
    assert context.references[0]["confidence"] == "database_observed"
