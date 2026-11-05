"""Account-scoped connection references and legacy database entry points."""
import json
from copy import deepcopy

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

import database_connection_routes as routes

AUTH = {"Authorization": "Bearer alice"}
HUB_CONFIG = {"connection_mode": "hub", "hub_resource_id": "resource-one",
              "hub_task": "analysis", "database": "reports"}
HUB_SOURCE = {"id": "hub_db_resource-one", "dbType": "postgresql",
              "label": "Hub · reports", "config": HUB_CONFIG}


@pytest.fixture
def service(monkeypatch):
    data = {"alice": {"connections": [HUB_SOURCE]}, "bob": {"connections": []}}
    def load(owner, filename, default=None):
        return deepcopy(data.get(owner, default))
    def save(owner, filename, value):
        data[owner] = deepcopy(value)
        return "saved"
    def identity(request):
        return {"Bearer alice": "alice", "Bearer bob": "bob"}.get(request.headers.get("authorization"))
    monkeypatch.setattr(routes, "database_catalog", lambda: {"connections": [{
        "resource_id": "resource-one", "resource_name": "Reports", "db_type": "postgresql",
        "database": "reports", "eligible": True}]})
    app = FastAPI()
    app.include_router(routes.create_router(identity, load, save))
    @app.api_route("/api/config/databases", methods=["GET", "POST", "DELETE"])
    async def config(request: Request):
        return {"query": dict(request.query_params), "body": await request.json() if request.method != "GET" else {}}
    @app.post("/api/db/test")
    @app.post("/v1/database/test")
    @app.post("/api/db/execute")
    async def database(request: Request):
        return await request.json()
    app.add_middleware(routes.DatabaseConnectionMiddleware, resolve_user=identity, load_config=load)
    with TestClient(app) as client:
        yield client, data, load


@pytest.mark.parametrize("method,path", [("get", "/api/resource-connections/databases"),
    ("post", "/api/resource-connections/databases"), ("get", "/api/config/databases"),
    ("post", "/api/db/test"), ("post", "/v1/database/test")])
def test_database_entry_points_require_authentication(service, method, path):
    client, _, _ = service
    assert client.request(method, path, json={}).status_code == 401


def test_saving_hub_reference_does_not_copy_browser_credentials_or_mutate_existing(service):
    client, data, _ = service
    response = client.post("/api/resource-connections/databases", headers=AUTH,
                           json={"resource_id": "resource-one"})
    assert response.status_code == 200, response.text
    connection = response.json()["connection"]
    assert connection["config"]["connection_mode"] == "hub"
    assert connection["config"]["hub_resource_id"] == "resource-one"
    assert "password" not in str(connection)
    assert len(data["alice"]["connections"]) == 1
    assert data["bob"]["connections"] == []


@pytest.mark.parametrize("payload", [{"resource_id": "unbound"},
    {"resource_id": "resource-one", "username": "bob"},
    {"resource_id": "resource-one", "password": "forged"}])
def test_unknown_resources_and_extra_settings_are_rejected(service, payload):
    client, _, _ = service
    assert client.post("/api/resource-connections/databases", headers=AUTH, json=payload).status_code in (403, 422)


def test_disabled_resource_cannot_be_saved(service, monkeypatch):
    client, _, _ = service
    monkeypatch.setattr(routes, "database_catalog", lambda: {"connections": [{
        "resource_id": "resource-one", "eligible": False}]})
    assert client.post("/api/resource-connections/databases", headers=AUTH,
                       json={"resource_id": "resource-one"}).status_code == 403


def test_legacy_config_owner_comes_from_token(service):
    client, _, _ = service
    assert client.get("/api/config/databases?username=bob", headers=AUTH).json()["query"]["username"] == "alice"
    result = client.post("/api/config/databases", headers=AUTH,
                         json={"username": "bob", "connection": {"id": "local", "config": {"database": "local"}}})
    assert result.json()["body"]["username"] == "alice"


def test_hub_execution_resolves_only_owned_saved_reference(service):
    client, _, _ = service
    body = {"username": "bob", "db_type": "mysql", "config": {
        **HUB_CONFIG, "password": "forged", "host": "forged"}, "sql": "SELECT 1"}
    response = client.post("/api/db/execute", headers=AUTH, json=body)
    assert response.status_code == 200
    assert response.json()["username"] == "alice"
    assert response.json()["config"] == HUB_CONFIG
    assert response.json()["db_type"] == "postgresql"
    assert client.post("/api/db/execute", headers={"Authorization": "Bearer bob"}, json=body).status_code == 403


def test_analysis_selection_uses_account_saved_configuration(service):
    _, _, load = service
    selected = routes.resolve_selected_sources("alice", [{"id": HUB_SOURCE["id"], "config": {
        "password": "forged"}}], load)
    assert selected == [HUB_SOURCE]
    with pytest.raises(routes.HTTPException) as error:
        routes.resolve_selected_sources("bob", [HUB_SOURCE], load)
    assert error.value.status_code == 403


def test_hub_test_can_validate_unsaved_reference_but_execution_cannot(service):
    client, _, _ = service
    body = {"db_type": "postgresql", "config": HUB_CONFIG}
    headers = {"Authorization": "Bearer bob"}
    assert client.post("/api/db/test", headers=headers, json=body).status_code == 200
    assert client.post("/api/db/execute", headers=headers, json=body).status_code == 403


def test_database_request_body_is_bounded(service):
    client, _, _ = service
    response = client.post("/api/db/test", headers=AUTH,
                           content=json.dumps({"padding": "a" * (routes.MAX_DATABASE_BODY + 1)}))
    assert response.status_code == 413


def test_cached_database_context_isolated_by_owner_session_and_selection():
    cached = {("alice", "session"): {"source_fingerprint": "resource-one", "context_text": "private schema"}}
    fingerprint = lambda source: source["id"]
    selected = [{"id": "resource-one"}]
    assert routes.selected_session_context(cached, "alice", "session", selected, fingerprint)["context_text"] == "private schema"
    assert routes.selected_session_context(cached, "bob", "session", selected, fingerprint) == {}
    assert routes.selected_session_context(cached, "alice", "session", [], fingerprint) == {}
    assert routes.selected_session_context(cached, "alice", "session", [{"id": "resource-two"}], fingerprint) == {}
