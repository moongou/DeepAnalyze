"""Bounded live database exploration used by the offline knowledge reconciler."""

import os
import asyncio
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


class _OdpsColumn:
    def __init__(self, name, data_type="string", comment=""):
        self.name, self.type, self.comment = name, data_type, comment


class _OdpsSchema:
    def __init__(self):
        self.columns = (_OdpsColumn("company_id", "bigint", "企业标识"), _OdpsColumn("company_name", comment="企业名称"))
        self.partitions = ()


class _OdpsTable:
    def __init__(self, name):
        self.name, self.table_schema, self.comment = name, _OdpsSchema(), "企业基础信息"


class _OdpsReader:
    schema = _OdpsSchema()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def __iter__(self):
        return iter(({"company_id": 1, "company_name": "敏感样例"},))


class _OdpsInstance:
    def __init__(self):
        self.reader_calls = []

    def open_reader(self, **kwargs):
        self.reader_calls.append(dict(kwargs))
        if kwargs.get("tunnel") is True:
            raise ConnectionError("Tunnel endpoint unavailable")
        return _OdpsReader()


class _OdpsClient:
    project = "private_project"

    def __init__(self, names):
        self.names = tuple(names)
        self.instances = []

    def list_tables(self, **_kwargs):
        return (_OdpsTable(name) for name in self.names)

    def get_table(self, name, **_kwargs):
        return _OdpsTable(name)

    def execute_sql(self, _sql, hints=None):
        assert hints and "odps.sql.allow.fullscan" in hints
        instance = _OdpsInstance()
        self.instances.append(instance)
        return instance


@pytest.mark.filterwarnings("ignore:urllib3 v2 only supports OpenSSL")
def test_maxcompute_full_sync_records_every_physical_table_without_sample_values(tmp_path, monkeypatch):
    import backend
    from business_knowledge.store import KnowledgeStore

    names = tuple(f"base_data.pub_company_{index:04d}" for index in range(1200))
    client = _OdpsClient(names)
    monkeypatch.setattr(backend, "_saved_database_preview_source", lambda *_args: ("maxcompute", {"host": "http://private", "database": "private_project"}, "私网ODPS"))
    monkeypatch.setattr(backend, "_build_maxcompute_client", lambda _config: client)
    monkeypatch.setattr(KnowledgeStore, "known_table_names", lambda _self: ("company_1199",))

    result = backend.sync_database_for_knowledge("alice", "source-odps", 1, KnowledgeStore(tmp_path / "knowledge"))

    assert result["tables_available"] == 1200 and result["tables_synced"] == 1200
    assert result["fields_synced"] == 2400 and result["complete"] is True
    entries = KnowledgeStore(tmp_path / "knowledge").search("base_data.pub_company_1199", limit=10)
    assert entries and "敏感样例" not in repr(entries)
    assert any("对应离线业务表名=company_1199" in item["description"] for item in entries)


@pytest.mark.filterwarnings("ignore:urllib3 v2 only supports OpenSSL")
def test_maxcompute_sql_preview_falls_back_from_private_tunnel(monkeypatch):
    import backend

    client = _OdpsClient(("yljfxfk_base_data_company_name",))
    monkeypatch.setattr(backend, "_build_maxcompute_client", lambda _config: client)
    body = {
        "db_type": "maxcompute",
        "config": {
            "host": "http://private-service", "database": "private_project",
            "user": "id", "password": "secret", "properties": "use_instance_tunnel=true",
        },
        "sql": "select * from yljfxfk_base_data_company_name limit 10",
        "preview": True,
        "max_rows": 10,
    }

    result = asyncio.run(backend.execute_db_sql(body))

    assert result["success"] is True and result["row_count"] == 1
    assert result["reader_mode"] == "legacy_result" and result["tunnel_fallback"] is True
    assert client.instances[0].reader_calls == [{"tunnel": True, "limit": True}, {"tunnel": False}]


@pytest.mark.filterwarnings("ignore:urllib3 v2 only supports OpenSSL")
def test_maxcompute_table_endpoint_returns_total_and_paginated_names(monkeypatch):
    import backend

    client = _OdpsClient(tuple(f"table_{index:04d}" for index in range(1500)))
    monkeypatch.setattr(backend, "_build_maxcompute_client", lambda _config: client)

    result = asyncio.run(backend.list_database_tables({
        "db_type": "maxcompute", "config": {}, "query": "table_12", "offset": 10, "limit": 20,
    }))

    assert result["success"] is True and result["total_available"] == 1500
    assert result["total_matched"] == 100 and len(result["tables"]) == 20
    assert result["tables"][0]["name"] == "table_1210"
