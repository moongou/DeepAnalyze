"""A user-triggered Hub diagnostic preserves stages without exposing business rows."""
from datetime import datetime
import sqlite3

import pytest

import hub_database as database
from hub_database_verification import verify_connection


class DiagnosticHub:
    config = {"agent": {"id": "project-a", "agent_key": "project-a"}}

    def __init__(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute("CREATE TABLE sample (code TEXT PRIMARY KEY)")
        self.connection.execute("INSERT INTO sample VALUES ('sensitive-record-value')")
        self.failure = ""
        self.eligible = True
        self.provider = "sqlite"
        self.health = "healthy"
        self.calls = []
        self.timeouts = []
        self.database = "private-db-a"
        self.route_revision = "a" * 64

    def resolve(self, capability, task=None):
        if self.failure in {"route", "all_unhealthy"}:
            raise RuntimeError("password=hidden-secret host=private-host")
        return {"trace_id": "route-trace", "configuration_fingerprint": self.route_revision, "candidates": [
            {"resource_id": "shared-db", "resource_name": "共享业务库", "resource_type": "database",
             "eligible": self.eligible, "health": self.health, "reason": "unhealthy password=hidden-secret"}]}

    def _request(self, method, path):
        self.calls = [*self.calls, {"path": path}]
        if path.endswith("/bindings"):
            if self.failure == "route":
                raise RuntimeError("hidden-secret")
            return [{"capability": "db.sql", "resource_id": "shared-db", "resource_name": "共享业务库",
                     "resource_type": "database", "conditions": {"task": "analysis"}, "enabled": True}]
        return {"provider_type": self.provider, "status": self.health, "config": {"database": self.database,
                "host": "private-host", "password": "hidden-secret"}, "credential_id": "credential-a"}

    def invoke(self, capability, operation, payload, **kwargs):
        sql = payload["sql"]
        self.calls = [*self.calls, {"sql": sql, **kwargs}]
        stage = ("connection" if "hub_connection_ok" in sql else "metadata" if "sqlite_master" in sql
                 or "pragma_table_info" in sql else "query")
        if self.failure == stage:
            raise RuntimeError("password=hidden-secret host=private-host")
        cursor = self.connection.execute(sql)
        columns = [item[0] for item in cursor.description]
        records = [dict(zip(columns, row)) for row in cursor.fetchmany(51)]
        return {"success": True, "resource_id": "shared-db", "trace_id": f"trace-{len(self.calls)}",
                "result": {"rows": records[:50], "truncated": len(records) > 50}}


@pytest.fixture
def hub(monkeypatch):
    import hub_resources
    fake = DiagnosticHub()
    def get_hub(timeout=120):
        fake.timeouts = [*fake.timeouts, timeout]
        return fake
    monkeypatch.setattr(hub_resources, "get_hub", get_hub)
    yield fake
    fake.connection.close()


def checks(record):
    return {check["stage"]: check for check in record["checks"]}


def test_successful_diagnostic_returns_safe_staged_evidence(hub):
    result = verify_connection("shared-db")
    record = result["verification"]
    assert result["success"] and record["status"] == "passed" and record["query_ok"]
    assert set(checks(record)) == {"route", "connection", "metadata", "query"}
    assert all(check["status"] == "passed" for check in record["checks"])
    assert record["capability"] == "db.sql" and record["task"] == "analysis"
    assert record["configuration_identity"].startswith("sha256:")
    assert record["table_count"] == 1 and record["trace_id"].startswith("trace-")
    assert record["started_at"].endswith("Z") and record["tested_at"].endswith("Z")
    assert datetime.fromisoformat(record["tested_at"].replace("Z", "+00:00")).tzinfo
    assert record["latency_ms"] >= 0
    assert all(timeout <= 15 for timeout in hub.timeouts)
    assert all(call["purpose"] == "test" and call["resource_id"] == "shared-db"
               for call in hub.calls if "sql" in call)
    assert all(secret not in repr(record) for secret in ("sensitive-record-value", "private-host", "hidden-secret", "private-db-a"))


@pytest.mark.parametrize("failure,expected", [
    ("route", ("failed", "skipped", "skipped", "skipped")),
    ("connection", ("passed", "failed", "skipped", "skipped")),
    ("metadata", ("passed", "passed", "failed", "skipped")),
    ("query", ("passed", "passed", "passed", "failed")),
])
def test_failed_stage_preserves_prior_success_and_has_repair_hint(hub, failure, expected):
    hub.failure = failure
    result = verify_connection("shared-db")
    record = result["verification"]
    assert not result["success"] and record["status"] == "failed"
    assert tuple(check["status"] for check in record["checks"]) == expected
    failed = checks(record)[failure]
    assert failed["message"] and failed["repair_hint"]
    assert "hidden-secret" not in repr(record) and "private-host" not in repr(record)


def test_no_tables_and_empty_table_are_partial_without_fabricated_success(hub):
    hub.connection.execute("DELETE FROM sample")
    empty = verify_connection("shared-db")["verification"]
    assert empty["status"] == "partial" and not empty["query_ok"]
    assert checks(empty)["query"]["code"] == "empty_result"
    hub.connection.execute("DROP TABLE sample")
    result = verify_connection("shared-db")
    record = result["verification"]
    assert not result["success"] and record["status"] == "partial"
    assert checks(record)["query"]["status"] == "partial"
    assert checks(record)["query"]["code"] == "no_tables"


def test_unbound_and_unsupported_resources_never_invoke_database(hub):
    result = verify_connection("unbound-db")
    assert checks(result["verification"])["route"]["status"] == "failed"
    assert not any("sql" in call for call in hub.calls)
    assert not any("unbound-db" in call.get("path", "") for call in hub.calls)
    hub.provider = "odps"
    record = verify_connection("shared-db")["verification"]
    assert checks(record)["route"]["code"] == "unsupported_driver"
    assert not any("sql" in call for call in hub.calls)


def test_catalog_includes_bound_unhealthy_resources_and_current_configuration_identity(hub):
    hub.eligible = False
    hub.health = "unhealthy"
    result = database.catalog()
    candidate = result["connections"][0]
    assert not candidate["eligible"] and candidate["health"] == "unhealthy"
    assert candidate["reason"] and candidate["repair_hint"]
    assert "hidden-secret" not in repr(result)
    record = verify_connection("shared-db")["verification"]
    assert record["configuration_identity"] == candidate["configuration_identity"]
    assert checks(record)["route"]["status"] == "failed"
    hub.database = "private-db-b"
    assert database.catalog()["connections"][0]["configuration_identity"] != record["configuration_identity"]


def test_all_unhealthy_resolution_failure_retains_current_project_bindings(hub):
    hub.failure = "all_unhealthy"
    hub.health = "unhealthy"
    catalog = database.catalog()
    assert len(catalog["connections"]) == 1 and not catalog["route_available"]
    assert catalog["connections"][0]["health"] == "unhealthy"
    assert any(call.get("path") == "/agents/project-a/bindings" for call in hub.calls)
    assert all(call.get("path") != "/resources" for call in hub.calls)


def test_verification_is_bounded_to_one_table_page_one_column_page_and_one_row(hub):
    for index in range(80):
        columns = ",".join(f"field_{field:03d} TEXT" for field in range(100))
        hub.connection.execute(f"CREATE TABLE other_{index:03d} ({columns})")
    result = verify_connection("shared-db")
    record = result["verification"]
    assert record["table_count"] == 81 and record["scanned_table_count"] <= 50
    metadata = [call["sql"] for call in hub.calls if "sql" in call
                and ("sqlite_master" in call["sql"] or "pragma_table_info" in call["sql"])]
    assert len(metadata) == 3
    assert not any("OFFSET" in sql for sql in metadata)
    assert sum("pragma_table_info" in sql for sql in metadata) == 1


def test_invalid_reference_is_rejected_without_io(hub):
    with pytest.raises(ValueError):
        verify_connection("../other")
    assert not hub.calls


def test_metadata_stage_timeout_stops_calls_and_keeps_prior_success(hub, monkeypatch):
    import hub_database_verification as verification
    now = [100.0]
    monkeypatch.setattr(verification.time, "monotonic", lambda: now[0])
    original = hub.invoke
    def invoke(capability, operation, payload, **kwargs):
        result = original(capability, operation, payload, **kwargs)
        if "sqlite_master" in payload["sql"] or "pragma_table_info" in payload["sql"]:
            now[0] += 6
        return result
    monkeypatch.setattr(hub, "invoke", invoke)
    record = verify_connection("shared-db")["verification"]
    assert tuple(check["status"] for check in record["checks"]) == ("passed", "passed", "failed", "skipped")
    assert checks(record)["metadata"]["code"] == "timeout"
    assert record["latency_ms"] == 18_000
    assert hub.timeouts[-1] <= 3
    assert not any(call.get("sql", "").startswith('SELECT "code"') for call in hub.calls)


def test_query_failure_retains_metadata_trace_without_exposing_error_text(hub, monkeypatch):
    hub.failure = "query"
    record = verify_connection("shared-db")["verification"]
    assert record["trace_id"]
    assert checks(record)["connection"]["trace_id"]
    assert "sensitive-record-value" not in repr(record)


def test_bound_fallback_does_not_mix_other_tasks_or_list_workspace_resources(hub, monkeypatch):
    hub.failure = "all_unhealthy"
    original = hub._request
    def request(method, path):
        if path.endswith("/bindings"):
            return [
                {"capability": "db.sql", "resource_id": "shared-db", "resource_name": "目标库", "conditions": {"task": "analysis"}, "enabled": True},
                {"capability": "db.sql", "resource_id": "chat-db", "resource_name": "聊天库", "conditions": {"task": "chat"}, "enabled": True},
                {"capability": "db.sql", "resource_id": "default-db", "resource_name": "默认库", "conditions": {}, "enabled": True},
                {"capability": "llm.chat", "resource_id": "model", "resource_name": "模型", "conditions": {}, "enabled": True},
            ]
        return original(method, path)
    monkeypatch.setattr(hub, "_request", request)
    assert [item["resource_id"] for item in database.catalog()["connections"]] == ["shared-db"]


def test_resource_detail_failure_is_local_to_one_catalog_item(hub, monkeypatch):
    monkeypatch.setattr(hub, "_request", lambda *args: (_ for _ in ()).throw(RuntimeError("private-host")))
    item = database.catalog()["connections"][0]
    assert not item["eligible"] and item["repair_hint"] and item["configuration_identity"] == ""
    assert "private-host" not in repr(item)


def test_transport_timeout_reason_is_classified_without_returning_raw_error(hub, monkeypatch):
    from urllib.error import URLError
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: (_ for _ in ()).throw(URLError(TimeoutError("private-host"))))
    record = verify_connection("shared-db")["verification"]
    assert checks(record)["connection"]["code"] == "timeout"
    assert "private-host" not in repr(record)


def test_total_deadline_bounds_the_remaining_stages(hub, monkeypatch):
    import hub_database_verification as verification
    now = [100.0]
    monkeypatch.setattr(verification.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(verification, "TOTAL_TIMEOUT_SECONDS", 5)
    original = hub.invoke
    def invoke(*args, **kwargs):
        result = original(*args, **kwargs)
        now[0] += 6
        return result
    monkeypatch.setattr(hub, "invoke", invoke)
    record = verify_connection("shared-db")["verification"]
    assert checks(record)["connection"]["code"] == "timeout"
    assert checks(record)["metadata"]["status"] == checks(record)["query"]["status"] == "skipped"
    assert all(timeout <= 5 for timeout in hub.timeouts)


@pytest.mark.parametrize("change", ["same_credential_key_rotation", "provider_address_change", "task_route_revision"])
def test_official_route_revision_invalidates_verification_when_safe_detail_is_unchanged(hub, change):
    import hashlib
    before = verify_connection("shared-db")["verification"]
    detail_before = hub._request("GET", "/resources/shared-db")
    hub.route_revision = hashlib.sha256(change.encode()).hexdigest()
    candidate = database.catalog()["connections"][0]
    assert hub._request("GET", "/resources/shared-db") == detail_before
    assert candidate["configuration_identity"] != before["configuration_identity"]
    assert verify_connection("shared-db")["verification"]["configuration_identity"] == candidate["configuration_identity"]


@pytest.mark.parametrize("revision", [None, "", "not-a-revision", "https://private-host/?token=hidden-secret"])
def test_missing_or_invalid_official_revision_is_unknown_instead_of_reusable(hub, revision):
    hub.route_revision = revision
    candidate = database.catalog()["connections"][0]
    record = verify_connection("shared-db")["verification"]
    assert candidate["configuration_identity"] == record["configuration_identity"] == ""
    assert "hidden-secret" not in repr(record)


def test_unhealthy_binding_fallback_has_unknown_configuration_identity(hub):
    previous = database.catalog()["connections"][0]["configuration_identity"]
    assert previous
    hub.failure = "all_unhealthy"
    current = database.catalog()["connections"][0]
    assert not current["eligible"] and current["configuration_identity"] == ""
    record = verify_connection("shared-db")["verification"]
    assert record["configuration_identity"] == "" and record["status"] == "failed"
