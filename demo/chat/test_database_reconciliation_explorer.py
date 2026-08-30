"""Bounded live database exploration used by the offline knowledge reconciler."""

import os
import sqlite3
import sys
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("DEEPANALYZE_DISABLE_FILE_SERVER", "1")


@pytest.mark.filterwarnings("ignore:urllib3 v2 only supports OpenSSL")
def test_explorer_reads_metadata_and_aggregate_samples_without_exposing_values(tmp_path, monkeypatch):
    import backend  # Imported lazily because the application registers optional integrations at import time.

    database = tmp_path / "sample.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE CUSTOMS_DECL (DECL_ID TEXT PRIMARY KEY, TRADE_MODE TEXT)")
        connection.executemany(
            "INSERT INTO CUSTOMS_DECL(DECL_ID, TRADE_MODE) VALUES (?, ?)",
            (("A-001", "0110"), ("A-002", None), ("A-003", None)),
        )
    monkeypatch.setattr(
        backend, "_saved_database_preview_source",
        lambda username, source_id: ("sqlite", {"database": str(database)}, "本地测试库"),
    )

    report = backend.explore_database_for_reconciliation("alice", "source-1")

    table = report["tables"][0]
    trade_mode = next(column for column in table["columns"] if column["name"] == "TRADE_MODE")
    assert report["tables_available"] == 1 and table["sample_rows"] == 3
    assert trade_mode["profile"]["null_count"] == 2 and trade_mode["profile"]["distinct_count"] == 1
    assert "A-001" not in repr(report)


@pytest.mark.filterwarnings("ignore:urllib3 v2 only supports OpenSSL")
def test_full_sync_reads_all_columns_and_only_one_row_existence_probe(tmp_path, monkeypatch):
    import backend
    from business_knowledge.store import KnowledgeStore

    database = tmp_path / "full.sqlite3"
    columns = ", ".join("COL_{:03d} TEXT".format(index) for index in range(260))
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE WIDE_TABLE (ID INTEGER PRIMARY KEY, {})".format(columns))
        connection.execute("CREATE TABLE EMPTY_TABLE (ID INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO WIDE_TABLE(ID, COL_000) VALUES (1, 'sensitive-value')")
    monkeypatch.setattr(
        backend, "_saved_database_preview_source",
        lambda username, source_id: ("sqlite", {"database": str(database)}, "本地测试库"),
    )

    result = backend.sync_database_for_knowledge("alice", "source-1", 1, KnowledgeStore(tmp_path / "knowledge"))

    assert result["tables_available"] == 2 and result["tables_synced"] == 2
    assert result["fields_synced"] == 262 and result["sampled_tables"] == 1 and result["empty_tables"] == 1
    store = KnowledgeStore(tmp_path / "knowledge")
    entries = store.search("COL_259", limit=10)
    assert any(item["confidence"] == "database_observed" for item in entries)
    assert "sensitive-value" not in repr(entries)
