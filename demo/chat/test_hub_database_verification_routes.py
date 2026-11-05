"""User-triggered diagnostics are isolated, bounded and never count as business evidence."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import database_connection_routes as routes

AUTH = {"Authorization": "Bearer alice"}
RESOURCE = {"resource_id": "db-one", "resource_name": "Reports", "db_type": "postgresql",
            "database": "reports", "eligible": True, "health": "healthy", "configuration_identity": "config-v1"}
RECORD = {"capability": "db.sql", "task": "analysis", "resource_id": "db-one",
          "configuration_identity": "config-v1", "status": "passed", "tested_at": "2026-10-27T07:00:00Z",
          "latency_ms": 14, "message": "只读验证通过", "query_ok": True, "metadata_readable": True,
          "checks": [{"stage": stage, "status": "passed", "message": "通过"}
                     for stage in ("route", "connection", "metadata", "query")]}


@pytest.fixture
def service(tmp_path, monkeypatch):
    def identity(request):
        return {"Bearer alice": "alice", "Bearer bob": "bob"}.get(request.headers.get("authorization"))
    def probe(resource_id):
        assert resource_id == "db-one"
        return {"success": True, "verification": deepcopy(RECORD)}
    monkeypatch.setattr(routes, "database_probe", probe, raising=False)
    monkeypatch.setattr(routes, "database_catalog", lambda: {"connections": [deepcopy(RESOURCE)]})
    app = FastAPI()
    app.include_router(routes.create_router(identity, lambda *args: {"connections": []}, lambda *args: "saved",
                                           root_for_user=lambda owner: tmp_path / owner))
    app.add_middleware(routes.DatabaseConnectionMiddleware, resolve_user=identity,
                       load_config=lambda *args: {"connections": []})
    with TestClient(app) as client:
        yield client, tmp_path


def verify(client, headers=AUTH, payload=None):
    return client.post("/api/resource-connections/databases/test", headers=headers,
                       json=payload or {"resource_id": "db-one"})


def test_diagnostic_requires_authentication_before_validation(service):
    client, _ = service
    assert verify(client, headers={}, payload={"invalid": True}).status_code == 401


def test_success_is_saved_only_for_account_resource_and_configuration(service, monkeypatch):
    client, _ = service
    result = verify(client)
    assert result.status_code == 200, result.text
    assert result.json()["verification"]["status"] == "passed"
    assert "business_verified" not in result.json()
    path = "/api/resource-connections/databases"
    saved = client.get(path, headers=AUTH).json()["connections"][0]["last_verification"]
    assert saved["resource_id"] == "db-one" and saved["latency_ms"] == 14
    assert client.get(path, headers={"Authorization": "Bearer bob"}).json()["connections"][0]["last_verification"] is None
    monkeypatch.setattr(routes, "database_catalog", lambda: {"connections": [{**RESOURCE, "configuration_identity": "config-v2"}]})
    assert client.get(path, headers=AUTH).json()["connections"][0]["last_verification"] is None


def test_empty_database_is_partial_and_keeps_completed_checks(service, monkeypatch):
    client, _ = service
    record = {**RECORD, "status": "partial", "query_ok": False,
              "message": "没有可读取的业务表，无法验证取数", "checks": [*RECORD["checks"][:3],
              {"stage": "query", "status": "partial", "message": "没有可读取的业务表"}]}
    monkeypatch.setattr(routes, "database_probe", lambda _: {"success": False, "verification": record})
    result = verify(client)
    assert result.status_code == 200
    assert not result.json()["success"]
    assert result.json()["verification"]["checks"][0]["status"] == "passed"
    assert result.json()["verification"]["checks"][-1]["status"] == "partial"


def test_diagnostic_request_does_not_accept_credentials_sql_or_username(service):
    client, _ = service
    for name in ("sql", "password", "username"):
        assert verify(client, payload={"resource_id": "db-one", name: "forged"}).status_code == 422


def test_diagnostic_has_rate_limit_independent_from_catalog_reads(service):
    client, _ = service
    for _ in range(4):
        assert verify(client).status_code == 200
    assert verify(client).status_code == 429
    assert client.get("/api/resource-connections/databases", headers=AUTH).status_code == 200


def test_concurrent_diagnostic_is_rejected_until_underlying_probe_finishes(service, monkeypatch):
    client, _ = service
    entered, release = Event(), Event()
    def blocking(_):
        entered.set()
        assert release.wait(5)
        return {"success": True, "verification": deepcopy(RECORD)}
    monkeypatch.setattr(routes, "database_probe", blocking)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(verify, client)
        try:
            assert entered.wait(3)
            assert verify(client).status_code == 409
        finally:
            release.set()
        assert first.result(timeout=3).status_code == 200


def test_diagnostic_subroute_has_actual_body_limit(service):
    client, _ = service
    response = client.post("/api/resource-connections/databases/test", headers=AUTH,
                           content='{"resource_id":"' + "a" * (routes.MAX_DATABASE_BODY + 1) + '"}')
    assert response.status_code == 413


def test_completed_probe_with_storage_failure_is_partial_and_cannot_look_persisted(service, monkeypatch):
    import hub_verification_store
    client, _ = service
    def fail(*args):
        raise OSError("password=do-not-expose")
    monkeypatch.setattr(hub_verification_store, "write_verification", fail)
    result = verify(client)
    assert result.status_code == 503
    verification = result.json()["detail"]["verification"]
    assert verification["status"] == "partial"
    assert verification["checks"][-1]["stage"] == "persistence"
    assert verification["checks"][-1]["status"] == "failed"
    assert "do-not-expose" not in result.text


def test_corrupt_verification_history_does_not_hide_live_database_health(service):
    import hub_verification_store
    client, root = service
    path = root / "alice" / hub_verification_store.VERIFICATION_FILE
    path.parent.mkdir()
    path.write_text("broken-json")
    result = client.get("/api/resource-connections/databases", headers=AUTH)
    assert result.status_code == 200
    data = result.json()
    assert data["connections"][0]["health"] == "healthy"
    assert data["connections"][0]["last_verification"] is None
    assert data["verification_warning"]
    assert path.read_text() == "broken-json"


def test_unknown_current_configuration_never_reuses_verification(service, monkeypatch):
    import hub_verification_store
    client, root = service
    hub_verification_store.write_verification(root / "alice", {**RECORD, "configuration_identity": ""})
    monkeypatch.setattr(routes, "database_catalog", lambda: {"connections": [{**RESOURCE, "configuration_identity": ""}]})
    response = client.get("/api/resource-connections/databases", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["connections"][0]["last_verification"] is None
