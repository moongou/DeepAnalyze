"""Hub database routing uses scoped references and preserves bounded query evidence."""
import sqlite3

import pytest

import hub_database as database


class FakeHub:
    def __init__(self, connection):
        self.connection = connection
        self.calls = []
        self.eligible = True
        self.provider = "sqlite"
        self.fail = False

    def resolve(self, capability, task=None):
        return {"candidates": [{"resource_id": "shared-db", "resource_name": "共享业务库",
                                "eligible": self.eligible, "reason": "disabled"}]}

    def _request(self, method, path):
        return {"provider_type": self.provider, "config": {"path": "private/path.sqlite",
                "password": "hidden-secret", "host": "private-host"}}

    def invoke(self, capability, operation, payload, **kwargs):
        self.calls = [*self.calls, {"capability": capability, "operation": operation,
                                  "payload": payload, **kwargs}]
        if self.fail:
            raise RuntimeError("password=hidden-secret host=private-host")
        cursor = self.connection.execute(payload["sql"])
        names = [item[0] for item in cursor.description]
        rows = [dict(zip(names, row)) for row in cursor.fetchmany(51)]
        return {"success": True, "resource_id": "shared-db", "result": {
            "rows": rows[:50], "row_count": min(len(rows), 50), "truncated": len(rows) > 50}}


@pytest.fixture
def hub(monkeypatch):
    import hub_resources
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE sample (code TEXT PRIMARY KEY, amount NUMERIC)")
    connection.executemany("INSERT INTO sample VALUES (?, ?)", [(f"{i:03d}", i) for i in range(61)])
    connection.execute("CREATE TABLE empty (id INTEGER)")
    fake = FakeHub(connection)
    monkeypatch.setattr(hub_resources, "get_hub", lambda **kwargs: fake)
    yield fake
    connection.close()


CONFIG = {"connection_mode": "hub", "hub_resource_id": "shared-db", "hub_task": "analysis", "database": "共享业务库"}


def test_catalog_exposes_only_safe_reference_fields(hub):
    result = database.catalog()
    assert result["route_available"]
    assert result["connections"][0]["resource_id"] == "shared-db"
    assert result["connections"][0]["db_type"] == "sqlite"
    assert "hidden-secret" not in repr(result) and "private-host" not in repr(result)


def test_query_pins_resource_and_clamps_upstream_limit(hub):
    result = database.query("sqlite", CONFIG, "SELECT code, amount FROM sample ORDER BY code", 50000)
    assert len(result["rows"]) == 50 and result["truncated"]
    assert result["rows"][0]["code"] == "000"
    assert result["columns"] == ["code", "amount"] and result["columns_complete"]
    assert result["value_transport"] == "hub_json" and not result["native_types_preserved"]
    assert result["type_warning"]
    assert hub.calls[-1]["resource_id"] == "shared-db"
    assert hub.calls[-1]["task"] == "analysis"


def test_empty_query_does_not_invent_columns(hub):
    result = database.query("sqlite", CONFIG, "SELECT id FROM empty")
    assert result["columns"] == [] and not result["columns_complete"]
    assert result["warning"]


@pytest.mark.parametrize("sql", ["DELETE FROM sample", "SELECT 1; SELECT 2", "WITH x AS (DELETE FROM sample RETURNING *) SELECT * FROM x", "SELECT load_extension('x')"])
def test_mutations_are_rejected_before_invocation(hub, sql):
    with pytest.raises(ValueError):
        database.query("sqlite", CONFIG, sql)
    assert not hub.calls


@pytest.mark.parametrize("change", [{"hub_resource_id": "other"}, {"hub_resource_id": "../resources"}, {"hub_task": "admin"}])
def test_unbound_or_invalid_references_fail_closed(hub, change):
    with pytest.raises((ValueError, database.HubDatabaseError)):
        database.query("sqlite", {**CONFIG, **change}, "SELECT 1")
    assert not hub.calls


def test_disabled_target_cannot_be_invoked(hub):
    hub.eligible = False
    with pytest.raises(database.HubDatabaseError):
        database.query("sqlite", CONFIG, "SELECT 1")
    assert not hub.calls


def test_provider_mismatch_and_unsupported_provider_fail_closed(hub):
    with pytest.raises(database.HubDatabaseError):
        database.query("mysql", CONFIG, "SELECT 1")
    hub.provider = "odps"
    with pytest.raises(database.HubDatabaseError):
        database.query("maxcompute", CONFIG, "SELECT 1")


def test_upstream_errors_do_not_leak_configuration(hub):
    hub.fail = True
    with pytest.raises(database.HubDatabaseError) as error:
        database.query("sqlite", CONFIG, "SELECT 1")
    assert "hidden-secret" not in str(error.value) and "private-host" not in str(error.value)


def test_snapshot_paginates_all_table_and_column_metadata(hub):
    for index in range(55):
        hub.connection.execute(f'CREATE TABLE table_{index:02d} (id TEXT)')
    fields = ", ".join(f"field_{index:03d} TEXT" for index in range(125))
    hub.connection.execute(f"CREATE TABLE wide ({fields})")
    result = database.snapshot("sqlite", CONFIG)
    assert result["table_count"] == 58 and result["loaded_table_count"] == 58
    wide = next(table for table in result["tables"] if table["name"] == "wide")
    assert len(wide["columns"]) == 125
    assert not result["truncated"] and "private/path" not in result["context_text"]


def test_preview_validates_table_and_recovers_columns_for_empty_result(hub):
    result = database.preview_table("sqlite", CONFIG, "empty", "source-a")
    assert result["columns"] == ["id"] and result["rows"] == []
    assert result["source_id"] == "source-a" and result["row_limit"] == 10
    assert len(database.preview_table("sqlite", CONFIG, "sample")["rows"]) == 10
    with pytest.raises(LookupError):
        database.preview_table("sqlite", CONFIG, "sample; DROP TABLE sample")


def test_find_graph_explore_and_sync_reuse_physical_metadata(hub):
    found = database.find_tables("sqlite", CONFIG, "sample", ())
    assert found[0]["id"] == "sample"
    assert database.find_tables("sqlite", CONFIG, "中文", ("sample",))[0]["id"] == "sample"
    graph = database.schema_graph("sqlite", CONFIG)
    assert len(graph["tables"]) == 2 and graph["relationships"] == []
    report = database.explore("sqlite", CONFIG, "source-a", 3)
    sample = next(table for table in report["tables"] if table["name"] == "sample")
    assert sample["sample_rows"] == 3
    assert sample["columns"][0]["profile"]["distinct_count"] == 3
    assert "000" not in repr(report)
    tables, count = database.full_sync_tables("sqlite", CONFIG, 1)
    assert count == 2 and next(table for table in tables if table["name"] == "sample")["sample_rows"] == 1


def test_connection_evidence_and_mode_detection(hub):
    assert database.is_hub_database(CONFIG) and not database.is_hub_database({})
    result = database.test_connection("sqlite", CONFIG)
    assert result["success"] and result["query_ok"] and result["metadata_readable"]
    assert all(call["purpose"] == "test" for call in hub.calls)


def test_unavailable_catalog_and_bad_inputs_are_explicit(hub, monkeypatch):
    import hub_resources
    monkeypatch.setattr(hub_resources, "get_hub", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("private-host")))
    result = database.catalog()
    assert not result["route_available"] and result["connections"] == []
    assert "private-host" not in repr(result)
    for sql in (None, "", "s" * 65537):
        with pytest.raises(ValueError):
            database.query("sqlite", CONFIG, sql)
    for limit in (0, True, "50"):
        with pytest.raises(ValueError):
            database._limit(limit)


def test_bad_upstream_shape_and_wrong_resource_are_rejected(hub, monkeypatch):
    for response in (None, {"resource_id": "other"}, {"success": False, "resource_id": "shared-db"},
                     {"success": True, "resource_id": "shared-db", "result": {"rows": [1]}},
                     {"success": True, "resource_id": "shared-db", "result": {"rows": [], "columns": [1]}}):
        monkeypatch.setattr(hub, "invoke", lambda *args, result=response, **kwargs: result)
        with pytest.raises(database.HubDatabaseError):
            database.query("sqlite", CONFIG, "SELECT 1")


def test_callback_validation_and_missing_identity(hub):
    validated = []
    def validate(sql):
        validated.append(sql)
        return sql
    database.query("sqlite", CONFIG, "SELECT 1 AS value;", validate_sql=validate)
    assert validated == ["SELECT 1 AS value"]
    with pytest.raises(ValueError):
        database.query("sqlite", {}, "SELECT 1")
    with pytest.raises(ValueError):
        database.query("sqlite", CONFIG, "SELECT 1", purpose="admin")


@pytest.mark.parametrize("dialect,provider", [("postgresql", "postgres"), ("mysql", "mysql")])
def test_network_database_metadata_keeps_schema_and_composite_key_pairs(hub, monkeypatch, dialect, provider):
    hub.provider = provider
    def invoke(capability, operation, payload, **kwargs):
        sql = payload["sql"]
        if "information_schema.tables" in sql:
            rows = [{"table_name": "orders", "schema_name": "public"}]
        elif "information_schema.columns" in sql:
            rows = [{"column_name": "code", "data_type": "character varying" if dialect == "postgresql" else "varchar",
                     "character_maximum_length": 42, "is_nullable": "NO", "is_pk": 1},
                    {"column_name": "region", "data_type": "varchar", "is_nullable": "YES", "is_pk": 1},
                    {"column_name": "amount", "data_type": "numeric" if dialect == "postgresql" else "decimal",
                     "numeric_precision": 18, "numeric_scale": 4, "is_nullable": "NO", "is_pk": 0}]
        elif sql.startswith('SELECT "code"') or sql.startswith('SELECT `code`'):
            rows = [{"code": "001"}]
        else:
            rows = [{"constraint_name": "fk_orders", "column_name": "code", "referred_schema": "master", "referred_table": "clients", "referred_column": "id"},
                    {"constraint_name": "fk_orders", "column_name": "region", "referred_schema": "master", "referred_table": "clients", "referred_column": "region_id"}]
        return {"success": True, "resource_id": "shared-db", "result": {"rows": rows, "truncated": False}}
    monkeypatch.setattr(hub, "invoke", invoke)
    snapshot = database.snapshot(dialect, CONFIG)
    table = snapshot["tables"][0]
    assert table["name"] == "public.orders" and table["columns"][0]["is_pk"]
    assert not table["columns"][0]["nullable"] and table["columns"][1]["nullable"]
    assert table["columns"][0]["type"] == "varchar(42)"
    assert table["columns"][2]["type"] == ("numeric(18,4)" if dialect == "postgresql" else "decimal(18,4)")
    synced, _ = database.full_sync_tables(dialect, CONFIG)
    assert synced[0]["columns"][0]["type"] == "varchar(42)"
    assert synced[0]["columns"][2]["type"] == table["columns"][2]["type"]
    from confirmed_dictionary_fusion import _length
    assert _length({"type": synced[0]["columns"][0]["type"]}) == "42"
    foreign = table["foreign_keys"][0]
    assert foreign["columns"] == ["code", "region"]
    assert foreign["referred_columns"] == ["id", "region_id"]
    assert snapshot["relationships"][0]["target_table_id"] == "master.clients"


def test_sync_sample_failure_preserves_metadata_and_reports_unavailable(hub, monkeypatch):
    original = hub.invoke
    def invoke(capability, operation, payload, **kwargs):
        if payload["sql"].startswith('SELECT "code" FROM "sample"'):
            raise RuntimeError("private-host hidden-secret")
        return original(capability, operation, payload, **kwargs)
    monkeypatch.setattr(hub, "invoke", invoke)
    tables, count = database.full_sync_tables("sqlite", CONFIG)
    sample = next(table for table in tables if table["name"] == "sample")
    assert sample["sample_state"] == "unavailable" and sample["sample_error"]
    assert sample["columns"] and "hidden-secret" not in repr(tables)
    with pytest.raises(ValueError):
        database.explore("sqlite", CONFIG, sample_row_limit=11)


def test_fast_exploration_reads_at_most_fifty_table_structures(hub):
    for index in range(60):
        hub.connection.execute(f'CREATE TABLE extra_{index:02d} (id INTEGER)')
    report = database.explore("sqlite", CONFIG)
    assert report["tables_available"] == 62 and len(report["tables"]) == 50
    structure_calls = [call for call in hub.calls if "pragma_table_info(" in call["payload"]["sql"]]
    assert len(structure_calls) == 50


def test_preview_bounds_large_cell_values(hub):
    hub.connection.execute("CREATE TABLE large (value TEXT)")
    hub.connection.execute("INSERT INTO large VALUES (?)", ("x" * 5000,))
    result = database.preview_table("sqlite", CONFIG, "large")
    assert len(result["rows"][0]["value"]) == 1001


def test_connection_without_tables_does_not_claim_business_query_verified(hub):
    hub.connection.execute("DROP TABLE sample")
    hub.connection.execute("DROP TABLE empty")
    result = database.test_connection("sqlite", CONFIG)
    assert result["success"] and result["metadata_readable"]
    assert not result["query_ok"] and result["table_count"] == 0


def test_metadata_failure_cannot_publish_partial_snapshot(hub, monkeypatch):
    original = hub.invoke
    def invoke(capability, operation, payload, **kwargs):
        if "pragma_table_info('sample')" in payload["sql"]:
            raise RuntimeError("private-host")
        return original(capability, operation, payload, **kwargs)
    monkeypatch.setattr(hub, "invoke", invoke)
    with pytest.raises(database.HubDatabaseError):
        database.snapshot("sqlite", CONFIG)
    with pytest.raises(database.HubDatabaseError):
        database.full_sync_tables("sqlite", CONFIG)


@pytest.mark.parametrize("metadata,expected", [
    ({"data_type": "character varying", "character_maximum_length": 32}, "varchar(32)"),
    ({"data_type": "character", "character_maximum_length": 3}, "char(3)"),
    ({"data_type": "numeric", "numeric_precision": 18, "numeric_scale": 0}, "numeric(18,0)"),
    ({"data_type": "numeric", "numeric_precision": 4, "numeric_scale": -2}, "numeric(4,-2)"),
    ({"data_type": "varchar", "character_maximum_length": -1}, "varchar"),
    ({"data_type": "varchar", "character_maximum_length": True}, "varchar"),
    ({"data_type": "numeric", "numeric_precision": 18}, "numeric"),
    ({"data_type": "NUMERIC(18,4)"}, "NUMERIC(18,4)"),
])
def test_type_sizes_require_actual_complete_metadata(metadata, expected):
    from hub_database_schema import _physical_type
    before = dict(metadata)
    assert _physical_type(metadata) == expected
    assert metadata == before
