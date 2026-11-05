"""Exercise the actual application, middleware rewrites and persistence together."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def application(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPANALYZE_DISABLE_FILE_SERVER", "1")
    with patch("threading.Thread.start"):
        import backend
    import hub_resources
    monkeypatch.setattr(backend, "CONFIG_BASE_DIR", str(tmp_path / "configs"))
    monkeypatch.setattr(backend, "WORKSPACE_BASE_DIR", str(tmp_path / "workspace"))
    def resolve(capability, **kwargs):
        if capability == "db.sql":
            raise RuntimeError("unbound")
        candidate = {"resource_id": "test-model", "resource_name": "Synthetic model",
                     "model_name": "model-one", "eligible": True}
        return {"primary": candidate, "candidates": [candidate]}
    monkeypatch.setattr(hub_resources, "get_hub", lambda **kwargs: SimpleNamespace(resolve=resolve))
    headers = {"Authorization": "Bearer " + backend.create_jwt_token("alice")}
    with TestClient(backend.app) as client:
        yield client, headers, tmp_path


def test_real_database_crud_uses_token_owner_and_atomic_store(application):
    client, headers, root = application
    source = {"id": "local", "dbType": "sqlite", "label": "Synthetic",
              "config": {"database": str(root / "synthetic.sqlite3")}}
    response = client.post("/v1/config/databases", headers=headers,
                           json={"username": "bob", "connection": source})
    assert response.status_code == 200, response.text
    assert response.json()["success"]
    loaded = client.get("/v1/config/databases?username=bob", headers=headers).json()
    assert loaded["connections"] == [source]
    assert not (root / "configs" / "bob").exists()
    assert client.request("DELETE", "/v1/config/databases", headers=headers,
                          json={"id": "local", "username": "bob"}).json()["success"]


def test_real_local_query_and_context_loading_still_work(application):
    client, headers, root = application
    database = root / "synthetic.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE items(code TEXT)")
        connection.execute("INSERT INTO items VALUES('001')")
    payload = {"db_type": "sqlite", "config": {"database": str(database)}, "session_id": "test"}
    assert client.post("/v1/database/test", headers=headers, json=payload).json()["success"]
    response = client.post("/v1/database/execute", headers=headers,
        json={**payload, "sql": "SELECT code FROM items", "preview": True})
    assert response.json()["rows"] == [{"code": "001"}]
    context = client.post("/v1/database/context/load", headers=headers, json=payload)
    assert context.json()["success"], context.text


def test_real_model_selection_rewrite_persists_account_reference(application):
    client, headers, root = application
    assert client.get("/v1/resource-connections/models").status_code == 401
    assert client.get("/v1/resources").status_code == 401
    response = client.put("/v1/resource-connections/models", headers=headers,
                          json={"task": "chat", "resource_id": "test-model"})
    assert response.status_code == 200, response.text
    roles = client.get("/v1/resource-connections/models", headers=headers).json()["roles"]
    assert roles["chat"]["selected_resource_id"] == "test-model"
    assert roles["analysis"]["selected_resource_id"] == ""
    assert "apiKey" not in (root / "configs" / "alice" / "hub_resource_preferences.json").read_text()
    databases = client.get("/v1/resource-connections/databases", headers=headers).json()
    assert not databases["route_available"] and not databases["connections"]


def test_real_hub_diagnostics_share_current_account_evidence_across_new_and_legacy_routes(application, monkeypatch):
    import database_connection_routes
    client, headers, root = application
    resource = {"resource_id": "db-one", "resource_name": "Synthetic database", "db_type": "postgresql",
                "database": "reports", "eligible": True, "health": "healthy", "configuration_identity": "config-v1"}
    verification = {"capability": "db.sql", "task": "analysis", "resource_id": "db-one",
                    "configuration_identity": "config-v1", "status": "passed", "tested_at": "2026-10-27T07:00:00Z",
                    "latency_ms": 12, "message": "只读查询验证通过", "query_ok": True, "metadata_readable": True,
                    "checks": [{"stage": stage, "status": "passed", "message": "通过"}
                               for stage in ("route", "connection", "metadata", "query")]}
    monkeypatch.setattr(database_connection_routes, "database_catalog", lambda: {"connections": [resource]})
    monkeypatch.setattr(database_connection_routes, "database_probe", lambda _: {"success": True, "verification": verification})
    path = "/v1/resource-connections/databases/test"
    assert client.post(path, json={"resource_id": "db-one"}).status_code == 401
    result = client.post(path, headers=headers, json={"resource_id": "db-one"})
    assert result.status_code == 200 and result.json()["verification"]["status"] == "passed"
    legacy = client.post("/v1/database/test", headers=headers, json={"username": "bob", "db_type": "postgresql",
        "config": {"connection_mode": "hub", "hub_resource_id": "db-one", "database": "reports"}})
    assert legacy.json()["query_ok"] is True, legacy.text
    assert legacy.json()["verification"]["checks"][-1]["stage"] == "query"
    saved = client.get("/v1/resource-connections/databases", headers=headers).json()["connections"][0]
    assert saved["last_verification"]["resource_id"] == "db-one"
    assert not (root / "configs" / "bob").exists()


@pytest.mark.parametrize("status", [409, 503])
def test_legacy_hub_test_preserves_diagnostic_status_and_structured_evidence(application, monkeypatch, status):
    import database_connection_routes
    from fastapi import HTTPException
    client, headers, _root = application
    resource = {"resource_id": "db-one", "resource_name": "Synthetic database", "db_type": "postgresql",
                "database": "reports", "eligible": True}
    monkeypatch.setattr(database_connection_routes, "database_catalog", lambda: {"connections": [resource]})
    detail = {"message": "验证尚未完成或结果未保存", "verification": {"status": "partial"}}
    def fail(*args):
        raise HTTPException(status, detail=detail)
    monkeypatch.setattr(database_connection_routes, "run_database_verification", fail)
    result = client.post("/v1/database/test", headers=headers, json={"db_type": "postgresql",
        "config": {"connection_mode": "hub", "hub_resource_id": "db-one", "database": "reports"}})
    assert result.status_code == status
    assert result.json()["detail"] == detail
