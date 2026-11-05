"""Portable Hub client. Copy this file beside agent.json; Python 3.10+, no pip install."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
from urllib import error, parse, request


_HUB_ERROR_CODES = frozenset({
    "CONFIG_MISSING", "AUTH_FAILED", "NETWORK_ERROR", "TIMEOUT", "RATE_LIMITED",
    "QUOTA_EXCEEDED", "MODEL_NOT_FOUND", "PERMISSION_DENIED", "SCHEMA_MISMATCH",
    "DIMENSION_MISMATCH", "DEPENDENCY_DOWN", "INVALID_RESPONSE", "UNSUPPORTED_CAPABILITY",
    "BILLING_ISSUE", "UNKNOWN_ERROR", "INVALID_INPUT",
})
_MAX_ERROR_BODY_BYTES = 65536


class HubRequestError(RuntimeError):
    """An HTTP response from Hub, with validated diagnostics and compatible text."""
    def __init__(self, status_code, message, error_code="", trace_id=""):
        super().__init__(f"Hub HTTP {status_code}: {message}")
        self.status_code = status_code
        self.hub_error_code = error_code
        self.hub_trace_id = trace_id


def _safe_trace(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) else ""


def _safe_message(value, token):
    if not isinstance(value, str) or not value or len(value) > 512:
        return "Hub request rejected"
    if any(ord(char) < 32 for char in value) or (token and token in value):
        return "Hub request rejected"
    if re.search(r"(?i)https?://|bearer\s+|(?:token|api.?key|password|secret|authorization)\s*[:=]", value):
        return "Hub request rejected"
    return value


def _hub_http_error(exc, token):
    try:
        data = exc.read(_MAX_ERROR_BODY_BYTES + 1)
        body = json.loads(data) if len(data) <= _MAX_ERROR_BODY_BYTES else {}
    except (ValueError, UnicodeDecodeError):
        body = {}
    body = body if isinstance(body, dict) else {}
    code = body.get("error_code")
    code = code if isinstance(code, str) and code in _HUB_ERROR_CODES else ""
    message = _safe_message(body.get("message") or body.get("detail") or code, token)
    trace = _safe_trace(body.get("trace_id")) or _safe_trace(exc.headers.get("X-Trace-Id") if exc.headers else "")
    return HubRequestError(exc.code, message, code, trace)


def _fields(source, fields):
    if not isinstance(source, dict):
        raise ValueError("Configuration fields must be an object")
    numeric = {"priority", "weight", "min_context_window", "max_cost_per_1k", "max_latency_ms"}
    boolean = {"enabled", "required", "streaming", "json_schema", "tool_calling"}
    arrays = {"fallback_chain", "modalities", "tags", "capabilities", "tasks"}
    selected = {key: source[key] for key in fields if key in source}
    for key, value in selected.items():
        if value is None:
            continue
        valid = (type(value) in (int, float) if key in numeric else
                 isinstance(value, bool) if key in boolean else
                 isinstance(value, list) and all(isinstance(item, str) for item in value)
                 if key in arrays else isinstance(value, str))
        if not valid:
            raise ValueError(f"Invalid configuration field: {key}")
    return selected


def _safe_snapshot(source):
    if not isinstance(source, dict):
        raise ValueError("Configuration must be an object")
    hub = _fields(source.get("hub", {}), ("base_url", "workspace_id", "workspace_name"))
    agent = _fields(source.get("agent", {}), ("id", "agent_key", "name"))
    bindings, requirements = source.get("bindings", []), source.get("requirements", [])
    if not isinstance(bindings, list) or not isinstance(requirements, list):
        raise ValueError("Bindings and requirements must be arrays")
    binding_fields = ("capability", "resource_id", "resource_name", "route_policy_id", "policy_name",
                      "priority", "weight", "mode", "enabled", "fallback_chain")
    condition_fields = ("task", "model_family", "min_context_window", "modalities", "streaming",
                        "json_schema", "tool_calling", "region", "data_residency", "max_cost_per_1k",
                        "max_latency_ms", "tags", "priority")
    return {"schema_version": source.get("schema_version"),
            "hub": {**hub, "api_key_env": "HUB_API_KEY"}, "agent": agent,
            **_fields(source, ("capabilities", "tasks")),
            "bindings": [{**_fields(item, binding_fields),
                          "conditions": _fields(item.get("conditions", {}), condition_fields)} for item in bindings],
            "requirements": [_fields(item, ("capability", "task", "required", "purpose")) for item in requirements]}


class HubClient:
    def __init__(self, config_path=None, timeout=30):
        self.config_path = Path(config_path) if config_path else Path(__file__).with_name("agent.json")
        self.config = _safe_snapshot(json.loads(self.config_path.read_text(encoding="utf-8")))
        self.timeout = timeout
        self._validate(self.config)

    @staticmethod
    def _validate(config):
        if config.get("schema_version") != 1 or not config.get("agent", {}).get("agent_key"):
            raise ValueError("Invalid agent.json: schema_version=1 and agent.agent_key are required")
        hub = config.get("hub", {})
        base_url = hub.get("base_url", "")
        url = parse.urlsplit(base_url)
        if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
                or url.query or url.fragment or any(char.isspace() for char in base_url)):
            raise ValueError("Hub base_url must be an HTTP(S) address without credentials or query")
        if not hub.get("workspace_id"):
            raise ValueError("Invalid agent.json: hub.workspace_id is required")

    def _request(self, method, path, payload=None):
        hub = self.config["hub"]
        headers = {"Content-Type": "application/json", "X-Workspace": hub["workspace_id"]}
        token = os.environ.get("HUB_API_KEY", "")
        if token:
            headers = {**headers, "X-Hub-Key": token}
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        runtime_url = os.environ.get("HUB_BASE_URL") or hub["base_url"]
        self._validate({**self.config, "hub": {**hub, "base_url": runtime_url}})
        base_url = runtime_url.rstrip("/")
        base_url = base_url[:-7] if base_url.endswith("/api/v1") else base_url
        req = request.Request(base_url + "/api/v1" + path,
                              data=data, headers=headers, method=method)
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                return json.load(response)
        except error.HTTPError as exc:
            raise _hub_http_error(exc, token) from None
        except error.URLError as exc:
            raise RuntimeError("Cannot connect to Hub; check its address and service status") from exc

    def resolve(self, capability, constraints=None, task=None):
        return self._request("POST", "/router/resolve", {
            "agent_key": self.config["agent"]["agent_key"], "capability": capability,
            "constraints": {**(constraints or {}), **({"task": task} if task is not None else {})}})

    def resource_status(self):
        agent_key = parse.quote(self.config["agent"]["agent_key"], safe="")
        return self._request("GET", f"/projects/{agent_key}/resources")

    def invoke(self, capability, operation, payload=None, constraints=None, task=None, purpose="business", resource_id=None):
        if purpose not in ("business", "test"):
            raise ValueError("purpose must be business or test")
        return self._request("POST", "/router/invoke", {
            "agent_key": self.config["agent"]["agent_key"], "capability": capability,
            "operation": operation, "payload": payload or {}, "purpose": purpose,
            "constraints": {**(constraints or {}), **({"task": task} if task is not None else {})},
            **({"resource_id": resource_id} if resource_id else {})})

    def trade_records(self, payload, task=None, purpose="business"):
        return self.invoke("data.trade", "query", payload, task=task, purpose=purpose)

    def company_profile(self, payload, task=None, purpose="business"):
        return self.invoke("data.company", "profile", payload, task=task, purpose=purpose)

    def news(self, payload, task=None, purpose="business"):
        return self.invoke("data.news", "search", payload, task=task, purpose=purpose)

    def sync(self):
        agent_id = parse.quote(self.config["agent"]["id"], safe="")
        query = parse.urlencode({"hub_base_url": self.config["hub"]["base_url"]})
        snapshot = _safe_snapshot(self._request("GET", f"/agents/{agent_id}/config?{query}"))
        self._validate(snapshot)
        if (snapshot["agent"]["id"] != self.config["agent"]["id"] or
                snapshot["agent"]["agent_key"] != self.config["agent"]["agent_key"]):
            raise ValueError("Hub returned a different agent; local configuration was not changed")
        temporary = self.config_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.config_path)
        self.config = snapshot
        return snapshot


def main():
    parser = argparse.ArgumentParser(description="Read or sync this agent's Hub configuration")
    parser.add_argument("command", choices=("status", "sync", "resolve"), nargs="?", default="status")
    parser.add_argument("capability", nargs="?")
    parser.add_argument("--task", default=None)
    args = parser.parse_args()
    hub = HubClient()
    if args.command == "resolve" and not args.capability:
        parser.error("resolve requires a capability, for example: resolve llm.chat")
    result = (hub.resolve(args.capability, task=args.task) if args.command == "resolve"
              else hub.sync() if args.command == "sync" else hub.resource_status())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
