"""Account-scoped Hub model choices must reach the actual routed invocation."""
import asyncio
import importlib.util
import json
from pathlib import Path
from threading import Event

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import hub_model_connections as models
import hub_resources


class FakeHub:
    def __init__(self):
        self.calls = []
        self.unavailable = False
        self.base_url = "https://provider.example/v1"
        self.revision = "revision-a"
        self.detail_reads = []
        self.resources = [
            {"resource_id": "resource-a", "resource_name": "Model A", "model_name": "model-a",
             "eligible": True, "health":"healthy", "reason": "可用", "config": {"api_key": "never-return"}},
            {"resource_id": "resource-b", "resource_name": "Model B", "model_name": "model-b",
             "eligible": False, "reason": "unhealthy"},
        ]

    def resolve(self, capability, task=None):
        self.calls = [*self.calls, ("resolve", capability, task)]
        if self.unavailable:
            raise RuntimeError("private endpoint and token")
        return {"primary": self.resources[0], "candidates": self.resources,
                "configuration_fingerprint":self.revision}

    def _request(self,method,path):
        self.detail_reads=[*self.detail_reads,path]
        row=next(item for item in self.resources if path.endswith('/'+item['resource_id']))
        return {"id":row["resource_id"],"resource_type":"llm","model_name":row["model_name"],
                "provider_id":"provider-a","base_url":self.base_url,"credential_id":"credential-a","config":{}}

    def invoke(self, capability, operation, payload, **kwargs):
        self.calls = [*self.calls, ("invoke", capability, operation, payload, kwargs)]
        return {"success": True, "resource_id": kwargs.get("resource_id") or "resource-a",
                "actual_model": "model-a", "trace_id": "trace-model",
                "result": {"content": "OK", "usage": {"prompt_tokens": 1, "completion_tokens": 1}}}


@pytest.fixture
def service(tmp_path, monkeypatch):
    hub = FakeHub()
    monkeypatch.setattr(hub_resources, "get_hub", lambda **kwargs: hub)
    app = FastAPI()
    app.add_middleware(models.HubModelBodyLimitMiddleware)
    app.include_router(models.create_router(
        lambda owner: tmp_path / owner,
        lambda request: {"Bearer alice": "alice", "Bearer bob": "bob"}.get(
            request.headers.get("authorization")),
    ))
    with TestClient(app) as client:
        yield client, hub, tmp_path


AUTH = {"Authorization": "Bearer alice"}
PREFIX = "/api/resource-connections/models"


@pytest.mark.parametrize("method,suffix", [("get", ""), ("put", ""), ("post", "/test")])
def test_model_routes_require_authentication(service, method, suffix):
    client, hub, root = service
    response = client.request(method, PREFIX + suffix, json={"task": "analysis", "resource_id": "resource-a"})
    assert response.status_code == 401
    assert hub.calls == []
    assert not (root / "default").exists()


def test_catalog_returns_only_bound_safe_models_and_keeps_task_choices_separate(service):
    client, _, _ = service
    data = client.get(PREFIX, headers=AUTH).json()
    assert data["success"] is True
    assert set(data["roles"]) == {"analysis", "chat", "parser"}
    assert data["roles"]["analysis"]["primary"]["resource_id"] == "resource-a"
    assert data["roles"]["parser"]["resources"][1]["eligible"] is False
    assert "never-return" not in json.dumps(data)


def test_save_model_reference_is_owned_atomic_and_preserves_unrelated_preferences(service):
    client, _, root = service
    owner = root / "alice"
    owner.mkdir()
    (owner / "hub_resource_preferences.json").write_text(json.dumps({"databases": ["keep"]}))
    response = client.put(PREFIX, headers=AUTH, json={"task": "parser", "resource_id": "resource-a"})
    assert response.status_code == 200
    saved = json.loads((owner / "hub_resource_preferences.json").read_text())
    assert saved == {"databases": ["keep"], "model_resources": {"parser": "resource-a"}}
    assert client.get(PREFIX, headers=AUTH).json()["roles"]["parser"]["selected_resource_id"] == "resource-a"
    other = client.get(PREFIX, headers={"Authorization": "Bearer bob"}).json()
    assert other["roles"]["parser"]["selected_resource_id"] == ""


@pytest.mark.parametrize("payload", [
    {"task": "foreign", "resource_id": "resource-a"},
    {"task": "analysis", "resource_id": "../secret"},
    {"task": "analysis", "resource_id": "resource-a", "username": "bob"},
    {"task": "analysis", "resource_id": 3},
])
def test_invalid_model_selections_are_rejected_before_hub(service, payload):
    client, hub, _ = service
    assert client.put(PREFIX, headers=AUTH, json=payload).status_code == 422
    assert hub.calls == []


@pytest.mark.parametrize("resource", ["missing", "resource-b"])
def test_unbound_or_ineligible_model_cannot_be_saved_or_tested(service, resource):
    client, hub, root = service
    for method, suffix in [("put", ""), ("post", "/test")]:
        response = client.request(method, PREFIX + suffix, headers=AUTH,
                                  json={"task": "analysis", "resource_id": resource})
        assert response.status_code == 409
    assert not any(call[0] == "invoke" for call in hub.calls)
    assert not (root / "alice" / "hub_resource_preferences.json").exists()


def test_clear_selection_follows_hub_without_requiring_current_route(service):
    client, hub, _ = service
    assert client.put(PREFIX, headers=AUTH, json={"task": "analysis", "resource_id": "resource-a"}).status_code == 200
    hub.unavailable = True
    response = client.put(PREFIX, headers=AUTH, json={"task": "analysis", "resource_id": ""})
    assert response.status_code == 200


def test_runtime_provider_uses_saved_reference_and_rechecks_live_eligibility(service):
    client, hub, root = service
    client.put(PREFIX, headers=AUTH, json={"task": "analysis", "resource_id": "resource-a"})
    provider = models.runtime_model_provider("alice", root_for_user=lambda user: root / user)
    assert provider["providerType"] == "hub" and provider["hub_resource_id"] == "resource-a"
    hub.resources = [{**row, "eligible": False} for row in hub.resources]
    with pytest.raises(ValueError, match="不可用|失效"):
        models.runtime_model_provider("alice", root_for_user=lambda user: root / user)


def test_runtime_default_provider_keeps_task_and_does_not_lookup_hub(service):
    _, hub, root = service
    provider = models.runtime_model_provider("bob", "chat", root_for_user=lambda user: root / user)
    assert provider["hub_resource_id"] == "" and provider["hub_task"] == "chat"
    assert hub.calls == []


def test_catalog_hub_failure_has_safe_diagnostic_and_preserves_selection(service):
    client, hub, _ = service
    client.put(PREFIX, headers=AUTH, json={"task": "analysis", "resource_id": "resource-a"})
    hub.unavailable = True
    response = client.get(PREFIX, headers=AUTH)
    assert response.status_code == 200
    role = response.json()["roles"]["analysis"]
    assert role["selected_resource_id"] == "resource-a" and role["resources"] == []
    assert role["error"] and "private endpoint" not in response.text


def test_manual_test_invokes_only_selected_resource_with_test_purpose(service):
    client, hub, _ = service
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "parser", "resource_id": "resource-a"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True and data["actual_model"] == "model-a"
    call = next(call for call in hub.calls if call[0] == "invoke")
    assert call[4] == {"task": "parser", "purpose": "test", "resource_id": "resource-a"}
    assert data["resource_id"] == "resource-a" and data["trace_id"] == "trace-model"


def test_openai_boundary_sends_explicit_resource_at_top_level(service):
    _, hub, _ = service
    client = hub_resources.openai_client(provider={"hub_resource_id": "resource-a", "hub_task": "parser"})
    result = client.chat.completions.create(model="ignored-provider-model", messages=[{"role": "user", "content": "hello"}])
    assert result.model == "model-a"
    call = next(call for call in hub.calls if call[0] == "invoke")
    assert call[4]["resource_id"] == "resource-a" and call[4]["task"] == "parser"
    assert "model" not in call[3]


def test_buffered_stream_preserves_missing_finish_reason(service, monkeypatch):
    _, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "model-a",
        "trace_id": "trace-missing-finish", "result": {"content": "partial"}})
    client = hub_resources.openai_client(resource_id="resource-a")
    chunks = list(client.chat.completions.create(messages=[], stream=True))
    assert chunks[-1].choices[0].finish_reason is None


@pytest.mark.parametrize("status,reason,expected", [
    ("completed", None, "stop"),
    ("incomplete", "max_output_tokens", "length"),
    ("incomplete", "content_filter", "content_filter"),
    ("incomplete", "unknown", None),
    ("failed", None, None),
    (None, None, None),
])
def test_responses_protocol_preserves_terminal_status(service, monkeypatch, status, reason, expected):
    _, hub, _ = service
    raw = {"status": status, "incomplete_details": {"reason": reason}}
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "model-a",
        "trace_id": "trace-responses", "result": {"protocol": "responses", "content": "text", "raw": raw}})
    client = hub_resources.openai_client(resource_id="resource-a")
    chunks = list(client.chat.completions.create(messages=[], stream=True))
    assert chunks[-1].choices[0].finish_reason == expected


def test_portable_sdk_pins_resource_without_putting_it_in_constraints(monkeypatch):
    sdk = hub_resources._module("hub_client")
    hub = sdk.HubClient()
    monkeypatch.setattr(hub, "_request", lambda method, path, payload: payload)
    payload = hub.invoke("db.sql", "query", {"sql": "SELECT 1"}, resource_id="resource-a")
    assert payload["resource_id"] == "resource-a" and "resource_id" not in payload["constraints"]


def test_async_openai_boundary_preserves_reference(service):
    _, hub, _ = service
    client = hub_resources.openai_client(task="chat", asynchronous=True, resource_id="resource-a")
    response = asyncio.run(client.chat.completions.create(messages=[{"role": "user", "content": "hello"}]))
    assert response.hub_resource_id == "resource-a"
    assert hub.calls[-1][4]["task"] == "chat"


def test_corrupt_preferences_are_reported_instead_of_silently_reset(service):
    client, _, root = service
    (root / "alice").mkdir()
    (root / "alice" / "hub_resource_preferences.json").write_text("broken")
    assert client.get(PREFIX, headers=AUTH).status_code == 503
    assert client.put(PREFIX, headers=AUTH, json={"task": "chat", "resource_id": ""}).status_code == 503


def test_openai_options_and_per_call_timeout_preserve_pinned_routing(service, monkeypatch):
    _, hub, _ = service
    observed_timeouts = []
    def get_hub(**kwargs):
        observed_timeouts.append(kwargs["timeout"])
        return hub
    monkeypatch.setattr(hub_resources, "get_hub", get_hub)
    original = hub_resources.openai_client(task="parser", purpose="test", resource_id="resource-a")
    client = original.with_options(timeout=60, max_retries=0)
    client.chat.completions.create(messages=[], timeout=30)
    assert observed_timeouts == [30]
    assert original is not client
    assert hub.calls[-1][4] == {"task": "parser", "purpose": "test", "resource_id": "resource-a"}


def test_test_requests_are_rate_limited_without_extra_upstream_calls(service):
    client, hub, _ = service
    for _ in range(4):
        assert client.post(PREFIX + "/test", headers=AUTH, json={"task": "chat"}).status_code == 200
    response = client.post(PREFIX + "/test", headers=AUTH, json={"task": "chat"})
    assert response.status_code == 429
    assert len([call for call in hub.calls if call[0] == "invoke"]) == 4


def test_hub_failure_does_not_save_reference_or_expose_private_errors(service):
    client, hub, root = service
    hub.unavailable = True
    response = client.put(PREFIX, headers=AUTH, json={"task": "analysis", "resource_id": "resource-a"})
    assert response.status_code == 503 and "private endpoint" not in response.text
    assert not (root / "alice").exists()
    response = client.post(PREFIX + "/test", headers=AUTH, json={"task": "analysis"})
    assert response.status_code == 502 and "private endpoint" not in response.text


@pytest.mark.parametrize("task,owner", [("other", "alice"), ("analysis", "../alice"), ("analysis", "")])
def test_runtime_rejects_invalid_task_or_account(service, task, owner):
    with pytest.raises(ValueError):
        models.runtime_model_provider(owner, task)


@pytest.mark.parametrize("content", ["[]", '{"model_resources":[]}', '{"model_resources":{"analysis":"../x"}}'])
def test_preferences_structure_is_validated(service, content):
    client, _, root = service
    (root / "alice").mkdir()
    (root / "alice" / "hub_resource_preferences.json").write_text(content)
    assert client.get(PREFIX, headers=AUTH).status_code == 503


@pytest.mark.parametrize("timeout", [0, -1, 1801, float("nan"), True, "120"])
def test_model_timeouts_are_bounded_before_hub_calls(service, timeout):
    _, hub, _ = service
    client = hub_resources.openai_client()
    with pytest.raises(ValueError, match="timeout"):
        client.chat.completions.create(messages=[], timeout=timeout)
    assert hub.calls == []


def test_explicit_resource_mismatch_is_rejected(service, monkeypatch):
    _, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {"resource_id": "other", "result": {"content": "ok"}})
    client = hub_resources.openai_client(resource_id="resource-a")
    with pytest.raises(RuntimeError, match="different model resource"):
        client.chat.completions.create(messages=[])


def test_oversized_model_body_is_rejected_without_hub_calls(service):
    client, hub, _ = service
    for content in [b"x" * 4097, iter([b"x" * 2048, b"x" * 2049])]:
        response = client.put(PREFIX, headers={**AUTH, "content-type": "application/json"}, content=content)
        assert response.status_code == 413
    assert hub.calls == []


@pytest.mark.parametrize("length", ["wrong", "-1"])
def test_invalid_model_body_length_is_rejected(service, length):
    client, hub, _ = service
    response = client.put(PREFIX, headers={**AUTH, "content-length": length}, content=b"{}")
    assert response.status_code == 400
    assert hub.calls == []


def test_catalog_includes_safe_health_and_no_stale_verification(service):
    client, hub, _=service
    role=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    assert role["primary"]["health"]=="healthy" and role["last_verification"] is None
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    assert response.status_code==200
    proof=response.json()["verification"]
    assert proof["status"]=="passed" and proof["tested_at"].endswith("Z")
    assert proof["latency_ms"]>=0 and proof["checks"][-1]["status"]=="passed"
    role=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    assert role["last_verification"]["trace_id"]=="trace-model"
    assert "business_verified" not in role["last_verification"]
    hub.resources=[{**row,"model_name":"changed-model"} for row in hub.resources]
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None


def test_failure_evidence_is_safe_and_replaces_previous_success(service,monkeypatch):
    client, hub, _=service
    client.post(PREFIX+"/test",headers=AUTH,json={"task":"chat","resource_id":"resource-a"})
    def broken(*args,**kwargs):
        raise RuntimeError("https://private.local token=SECRET")
    monkeypatch.setattr(hub,"invoke",broken)
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"chat","resource_id":"resource-a"})
    assert response.status_code==502
    proof=response.json()["detail"]["verification"]
    assert proof["status"]=="failed" and proof["checks"][-1]["stage"]=="invocation"
    assert proof["suggestion"] and "SECRET" not in response.text and "private.local" not in response.text
    role=client.get(PREFIX,headers=AUTH).json()["roles"]["chat"]
    assert role["last_verification"]["status"]=="failed"


@pytest.mark.parametrize("selected,providers,expected_thinking", [
    ("resource-a", {"resource-a": "zhipu", "resource-b": "deepseek"}, True),
    ("resource-b", {"resource-a": "zhipu", "resource-b": "deepseek"}, False),
    ("", {"resource-a": "zhipu", "resource-b": "deepseek"}, False),
    ("", {"resource-a": "zhipu", "resource-b": "zhipu"}, True),
])
def test_verification_thinking_follows_actual_routing_candidates(service, monkeypatch, selected, providers, expected_thinking):
    client, hub, _ = service
    hub.resources = [hub.resources[0], {**hub.resources[1], "eligible": True}]
    original_detail, original_invoke = hub._request, hub.invoke

    def detail(method, path):
        resource = path.rsplit("/", 1)[-1]
        return {**original_detail(method, path), "provider_type": providers[resource]}

    def invoke(capability, operation, payload, **kwargs):
        assert 16 <= payload["max_tokens"] <= 1024
        assert (payload.get("thinking") == {"type": "disabled"}) is expected_thinking
        assert kwargs.get("resource_id") == (selected or None)
        result = original_invoke(capability, operation, payload, **kwargs)
        if selected == "resource-b":
            return {**result, "actual_model": "model-b"}
        return result

    monkeypatch.setattr(hub, "_request", detail)
    monkeypatch.setattr(hub, "invoke", invoke)
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": selected})
    assert response.status_code == 200
    assert response.json()["verification"]["status"] == "passed"


def test_empty_model_reply_exposes_safe_trace_and_never_reasoning(service, monkeypatch):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "model-a",
        "trace_id": "trace-empty", "result": {"content": "", "finish_reason": "length",
                                                  "reasoning_content": "SECRET REASONING"}})
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert response.status_code == 502 and proof["status"] == "failed"
    assert proof["error_code"] == "EMPTY_MODEL_RESPONSE"
    assert proof["trace_id"] == "trace-empty"
    assert proof["checks"][-1]["stage"] == "response"
    assert "正文" in proof["message"] and "SECRET" not in response.text
    saved = client.get(PREFIX, headers=AUTH).json()["roles"]["analysis"]["last_verification"]
    assert saved["trace_id"] == "trace-empty" and saved["error_code"] == "EMPTY_MODEL_RESPONSE"


def test_mixed_default_fallback_keeps_hub_selection_and_no_vendor_specific_options(service, monkeypatch):
    client, hub, _ = service
    hub.resources = [hub.resources[0], {**hub.resources[1], "eligible": True}]
    original = hub._request
    monkeypatch.setattr(hub, "_request", lambda method, path: {
        **original(method, path), "provider_type": "zhipu" if path.endswith("/resource-a") else "deepseek"})
    calls = []
    def fallback(capability, operation, payload, **kwargs):
        calls.append((payload, kwargs))
        return {"success": True, "resource_id": "resource-b", "actual_model": "model-b",
                "trace_id": "trace-fallback", "result": {"content": "OK"}}
    monkeypatch.setattr(hub, "invoke", fallback)
    response = client.post(PREFIX + "/test", headers=AUTH, json={"task": "analysis"})
    assert response.status_code == 200 and response.json()["resource_id"] == "resource-b"
    assert len(calls) == 1 and calls[0][1].get("resource_id") is None
    assert "thinking" not in calls[0][0] and "备选" in response.json()["message"]


@pytest.mark.parametrize("selected,provider,model,expected", [
    ("resource-b", "deepseek", "deepseek-flash", True),
    ("", "deepseek", "deepseek-flash", True),
    ("", "deepseek", "deepseek-reasoner", False),
    ("", "other", "deepseek-flash", False),
])
def test_test_thinking_respects_deepseek_flash_support_and_mixed_fallback(service, monkeypatch, selected, provider, model, expected):
    client, hub, _ = service
    hub.resources = [hub.resources[0], {**hub.resources[1], "eligible": True, "model_name": model}]
    original = hub._request
    monkeypatch.setattr(hub, "_request", lambda method, path: {
        **original(method, path), "provider_type": "zhipu" if path.endswith("/resource-a") else provider})
    calls = []
    def invoke(capability, operation, payload, **kwargs):
        calls.append((payload, kwargs))
        resource = selected or "resource-a"
        return {"success": True, "resource_id": resource, "actual_model": model if selected else "model-a",
                "trace_id": "trace-model", "result": {"content": "OK"}}
    monkeypatch.setattr(hub, "invoke", invoke)
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": selected})
    assert response.status_code == 200
    assert len(calls) == 1 and calls[0][1].get("resource_id") == (selected or None)
    assert (calls[0][0].get("thinking") == {"type": "disabled"}) is expected


def test_large_default_candidate_set_does_not_fetch_every_detail(service, monkeypatch):
    client, hub, _ = service
    hub.resources = [hub.resources[0], *[{"resource_id": f"extra-{i}", "resource_name": f"extra {i}",
                      "model_name": "unknown", "eligible": True} for i in range(8)]]
    original = hub._request
    monkeypatch.setattr(hub, "_request", lambda method, path: {**original(method, path), "provider_type": "zhipu"})
    response = client.post(PREFIX + "/test", headers=AUTH, json={"task": "analysis"})
    assert response.status_code == 200
    assert hub.detail_reads == ["/resources/resource-a"]
    assert "thinking" not in next(call[3] for call in hub.calls if call[0] == "invoke")


@pytest.mark.parametrize("result,error_code", [
    ({"content": "partial", "finish_reason": "length"}, "MODEL_RESPONSE_TRUNCATED"),
    ({"content": "partial", "finish_reason": "content_filter"}, "MODEL_RESPONSE_REFUSED"),
    ({"content": "partial", "refusal": "private refusal"}, "MODEL_RESPONSE_REFUSED"),
    ({"content": "", "tool_calls": [{"id": "call-1", "function": {"name": "test"}}]}, "EMPTY_MODEL_RESPONSE"),
])
def test_incomplete_refused_or_tool_only_reply_does_not_pass(service, monkeypatch, result, error_code):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "model-a",
        "trace_id": "trace-unusable", "result": result})
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert response.status_code == 502 and proof["status"] == "failed"
    assert proof["error_code"] == error_code and proof["trace_id"] == "trace-unusable"
    assert proof["checks"][-1]["stage"] == "response"
    assert "private refusal" not in response.text


def test_empty_model_reply_does_not_expose_unsafe_trace(service, monkeypatch):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "model-a",
        "trace_id": "token=SECRET", "result": {"content": "", "reasoning_content": "private"}})
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert proof["error_code"] == "EMPTY_MODEL_RESPONSE" and "trace_id" not in proof
    assert "SECRET" not in response.text and "private" not in response.text


def test_empty_default_fallback_is_recorded_against_actual_resource(service, monkeypatch):
    client, hub, _ = service
    hub.resources = [hub.resources[0], {**hub.resources[1], "eligible": True}]
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-b", "actual_model": "model-b",
        "trace_id": "trace-fallback-empty", "result": {"content": "", "reasoning_content": "private"}})
    response = client.post(PREFIX + "/test", headers=AUTH, json={"task": "analysis"})
    proof = response.json()["detail"]["verification"]
    assert response.status_code == 502 and proof["resource_id"] == "resource-b"
    assert proof["resource_name"] == "Model B" and proof["trace_id"] == "trace-fallback-empty"
    assert client.get(PREFIX, headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None
    client.put(PREFIX, headers=AUTH, json={"task": "analysis", "resource_id": "resource-b"})
    assert client.get(PREFIX, headers=AUTH).json()["roles"]["analysis"]["last_verification"]["status"] == "failed"


def test_empty_default_unrecognized_response_does_not_blame_primary(service, monkeypatch):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "unrecognized", "actual_model": "model-x",
        "trace_id": "trace-unknown", "result": {"content": ""}})
    response = client.post(PREFIX + "/test", headers=AUTH, json={"task": "analysis"})
    proof = response.json()["detail"]["verification"]
    assert proof["resource_id"] == "" and proof["configuration_identity"] == ""
    assert client.get(PREFIX, headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None


def test_successful_content_with_unsafe_trace_cannot_pass_or_leak(service, monkeypatch):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "model-a",
        "trace_id": "token=SECRET", "result": {"content": "OK"}})
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert response.status_code == 502 and proof["status"] == "failed"
    assert "trace_id" not in proof and "SECRET" not in response.text


def test_resource_display_name_cannot_substitute_for_actual_model(service, monkeypatch):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "resource_name": "model-a",
        "trace_id": "trace-missing-model", "result": {"content": "OK"}})
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert response.status_code == 502 and proof["status"] == "failed"
    assert proof["error_code"] == "HUB_RESPONSE_MISMATCH"


@pytest.mark.parametrize("error,code", [
    ("Hub HTTP 429: token=SECRET", "HUB_RATE_LIMIT"),
    ("Hub HTTP 401: https://private.local", "HUB_AUTH_FAILED"),
    ("Cannot connect to Hub; check its address and service status", "HUB_UNAVAILABLE"),
])
def test_invocation_errors_report_only_safe_classification(service, monkeypatch, error, code):
    client, hub, _ = service
    def fail(*args, **kwargs):
        raise RuntimeError(error)
    monkeypatch.setattr(hub, "invoke", fail)
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert proof["error_code"] == code and proof["checks"][-1]["stage"] == "invocation"
    assert "SECRET" not in response.text and "private.local" not in response.text


def test_changed_default_or_explicit_choice_does_not_reuse_other_resource_success(service):
    client, hub, _=service
    client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis"})
    hub.resources=[{**hub.resources[1],"eligible":True},hub.resources[0]]
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None
    client.put(PREFIX,headers=AUTH,json={"task":"analysis","resource_id":"resource-b"})
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None


def test_default_fallback_records_only_actual_model_success(service,monkeypatch):
    client, hub, root=service
    hub.resources=[hub.resources[0],{**hub.resources[1],"eligible":True}]
    def fallback(*args,**kwargs):
        assert kwargs.get("resource_id") is None
        return {"success":True,"resource_id":"resource-b","actual_model":"model-b","trace_id":"trace-fallback",
                "result":{"content":"OK"}}
    monkeypatch.setattr(hub,"invoke",fallback)
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis"})
    assert response.status_code==200
    proof=response.json()["verification"]
    assert proof["resource_id"]=="resource-b" and proof["actual_model"]=="model-b"
    assert "备选" in proof["message"]
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None
    client.put(PREFIX,headers=AUTH,json={"task":"analysis","resource_id":"resource-b"})
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"]["trace_id"]=="trace-fallback"


def test_invalid_response_model_or_trace_does_not_mark_verification_passed(service,monkeypatch):
    client, hub, _=service
    monkeypatch.setattr(hub,"invoke",lambda *args,**kwargs:{"success":True,"resource_id":"resource-a",
        "actual_model":"wrong-model","result":{"content":"OK"}})
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    assert response.status_code==502
    proof=response.json()["detail"]["verification"]
    assert proof["status"]=="failed" and proof["checks"][-1]["stage"]=="response"


def test_response_identity_failure_retains_safe_trace_without_trusting_model(service, monkeypatch):
    client, hub, _ = service
    monkeypatch.setattr(hub, "invoke", lambda *args, **kwargs: {
        "success": True, "resource_id": "resource-a", "actual_model": "wrong-model",
        "trace_id": "trace-mismatch", "result": {"content": "OK"}})
    response = client.post(PREFIX + "/test", headers=AUTH,
                           json={"task": "analysis", "resource_id": "resource-a"})
    proof = response.json()["detail"]["verification"]
    assert proof["status"] == "failed" and proof["error_code"] == "HUB_RESPONSE_MISMATCH"
    assert proof["trace_id"] == "trace-mismatch" and "actual_model" not in proof


def test_persistence_failure_is_visible_without_discarding_real_test_result(service,monkeypatch):
    from hub_verification_store import VerificationStoreError
    client, _, _=service
    def unavailable(*args):
        raise VerificationStoreError("store unavailable")
    monkeypatch.setattr(models,"write_verification",unavailable)
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    assert response.status_code==200
    proof=response.json()["verification"]
    assert proof["status"]=="partial" and proof["trace_id"]=="trace-model"
    assert proof["checks"][-1]["stage"]=="persistence"


def test_cancelling_http_wait_does_not_release_running_account_verification(service,monkeypatch):
    from hub_verification_store import VerificationBusyError
    _, hub, root=service
    started, release=Event(),Event()
    original=hub.invoke
    def blocked(*args,**kwargs):
        started.set()
        assert release.wait(3)
        return original(*args,**kwargs)
    monkeypatch.setattr(hub,"invoke",blocked)
    async def run():
        pending=asyncio.create_task(asyncio.to_thread(models._verify_and_record,root/"alice","analysis","resource-a"))
        for _ in range(200):
            if started.is_set():
                break
            await asyncio.sleep(.002)
        assert started.is_set()
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        try:
            with pytest.raises(VerificationBusyError):
                await asyncio.to_thread(models._verify_and_record,root/"alice","chat","resource-a")
        finally:
            release.set()
    asyncio.run(run())
    assert len([call for call in hub.calls if call[0]=="invoke"])==1


def test_busy_account_test_returns_409_and_does_not_invoke(service):
    from hub_verification_store import verification_slot
    client, hub, root=service
    with verification_slot(root/"alice"):
        response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis"})
    assert response.status_code==409
    assert "正在执行" in response.json()["detail"]["message"]
    assert not any(call[0]=="invoke" for call in hub.calls)


def test_unknown_health_is_normalized_and_corrupt_history_is_not_presented_as_success(service):
    from hub_verification_store import VERIFICATION_FILE
    client, hub, root=service
    (root/"alice").mkdir()
    (root/"alice"/VERIFICATION_FILE).write_text("broken")
    hub.resources=[{**row,"health":"unexpected"} for row in hub.resources]
    role=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    assert role["primary"]["health"]=="unknown" and role["last_verification"] is None
    assert role["resources"] and role["primary"]["eligible"] is True
    assert "历史" in role["verification_error"] and "读取" in role["verification_error"]
    assert (root/"alice"/VERIFICATION_FILE).read_text()=="broken"


def test_same_model_resource_endpoint_change_invalidates_success_and_hash_is_ui_matchable(service):
    client, hub, _=service
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    proof=response.json()["verification"]
    before=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    assert before["primary"]["configuration_identity"]==proof["configuration_identity"]
    assert before["resources"][0]["configuration_identity"]==proof["configuration_identity"]
    hub.base_url="https://changed-provider.example/v1"
    after=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    assert after["primary"]["configuration_identity"]!=proof["configuration_identity"]
    assert after["last_verification"] is None
    assert "changed-provider" not in json.dumps(after)


def test_model_catalog_caches_same_bound_resource_detail_across_tasks(service):
    client, hub, _=service
    client.get(PREFIX,headers=AUTH)
    assert sorted(hub.detail_reads)==["/resources/resource-a","/resources/resource-b"]


def test_detail_failure_does_not_reuse_old_success_or_expose_private_error(service,monkeypatch):
    client, hub, _=service
    client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    def unavailable(*args):
        raise RuntimeError("https://private.local token=SECRET")
    monkeypatch.setattr(hub,"_request",unavailable)
    response=client.get(PREFIX,headers=AUTH)
    role=response.json()["roles"]["analysis"]
    assert role["last_verification"] is None and role["verification_error"]
    assert role["primary"]["configuration_identity"]==""
    assert "private.local" not in response.text and "SECRET" not in response.text


def test_credential_revision_change_invalidates_old_success_with_same_model_and_endpoint(service):
    client, hub, _=service
    client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"]
    hub.revision="credential-key-version-changed"
    assert client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]["last_verification"] is None


def test_missing_configuration_revision_is_unknown_and_test_does_not_call_model(service):
    client, hub, _=service
    hub.revision=""
    role=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    assert role["last_verification"] is None and role["verification_error"]
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    assert response.status_code==502
    assert response.json()["detail"]["verification"]["checks"][-1]["stage"]=="route"
    assert not any(call[0]=="invoke" for call in hub.calls)


def test_manual_model_verification_reads_only_selected_resource_detail(service):
    client, hub, _=service
    unrelated=[{**hub.resources[0],"resource_id":f"unrelated-{index}"} for index in range(50)]
    hub.resources=[hub.resources[0],*unrelated]
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis","resource_id":"resource-a"})
    assert response.status_code==200
    assert hub.detail_reads==["/resources/resource-a"]


def test_fallback_detail_is_loaded_only_after_actual_eligible_response(service,monkeypatch):
    client, hub, _=service
    hub.resources=[hub.resources[0],{**hub.resources[1],"eligible":True}]
    def fallback(*args,**kwargs):
        assert hub.detail_reads==["/resources/resource-a"]
        return {"success":True,"resource_id":"resource-b","actual_model":"model-b","trace_id":"trace-fallback",
                "result":{"content":"OK"}}
    monkeypatch.setattr(hub,"invoke",fallback)
    response=client.post(PREFIX+"/test",headers=AUTH,json={"task":"analysis"})
    assert response.status_code==200
    assert hub.detail_reads==["/resources/resource-a","/resources/resource-b"]
    proof=response.json()["verification"]
    role=client.get(PREFIX,headers=AUTH).json()["roles"]["analysis"]
    actual=next(row for row in role["resources"] if row["resource_id"]=="resource-b")
    assert proof["configuration_identity"]==actual["configuration_identity"]
    assert proof["configuration_identity"]!=role["primary"]["configuration_identity"]
