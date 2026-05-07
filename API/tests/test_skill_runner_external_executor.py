import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from skill_runner import SkillExecutionError, execute_installed_skill


def _external_skill(skill_id: str = "external-demo"):
    return {
        "id": skill_id,
        "name": "External Demo",
        "version": "1.0.0",
        "runtime": "workflow",
        "entrypoint": "builtin:external_skill_reference",
        "permissions": ["data.read"],
        "description": "external demo skill",
        "compatibility": "通用",
        "install_commands": {},
        "requires": [],
        "source": "test",
    }


def test_external_skill_reference_defaults_to_metadata_only():
    skill = _external_skill("ext-meta")
    install_state = {
        "permissions_granted": ["data.read"],
        "config": {},
    }

    run = execute_installed_skill(skill=skill, install_state=install_state, context={"probe": "x"})

    assert run["runtime"] == "workflow"
    assert run["meta"]["execution_mode"] == "metadata_only"
    assert run["output"]["external_reference"] is True
    assert run["output"]["skill_id"] == "ext-meta"


class _RetryHandler(BaseHTTPRequestHandler):
    attempts = 0
    last_payload = {}

    def log_message(self, fmt, *args):
        return

    def do_POST(self):
        type(self).attempts += 1
        content_length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(content_length).decode("utf-8")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {}
        type(self).last_payload = payload

        if type(self).attempts == 1:
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":"temporary_overload"}')
            return

        body = json.dumps(
            {
                "ok": True,
                "echo": payload.get("context", {}).get("probe"),
                "external_skill_id": payload.get("skill", {}).get("external_skill_id"),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_external_skill_reference_http_executor_with_retry():
    _RetryHandler.attempts = 0
    _RetryHandler.last_payload = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _RetryHandler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()

    try:
        endpoint = f"http://127.0.0.1:{server.server_address[1]}/run"
        skill = _external_skill("ext-http")
        install_state = {
            "permissions_granted": ["data.read"],
            "config": {
                "external_skill_id": "vendor/ext-http",
                "external_executor": {
                    "type": "http",
                    "endpoint": endpoint,
                    "max_retries": 2,
                    "retry_backoff_sec": 0.01,
                },
            },
        }

        run = execute_installed_skill(skill=skill, install_state=install_state, context={"probe": "ping"})

        assert run["runtime"] == "workflow"
        assert run["meta"]["execution_mode"] == "external_http"
        assert run["meta"]["attempts"] == 2
        assert run["output"]["executed"] is True
        assert run["output"]["executor_type"] == "http"
        assert run["output"]["result"]["ok"] is True
        assert run["output"]["result"]["echo"] == "ping"
        assert _RetryHandler.last_payload.get("skill", {}).get("external_skill_id") == "vendor/ext-http"
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_external_skill_reference_http_executor_from_context_is_sanitized():
    _RetryHandler.attempts = 0
    _RetryHandler.last_payload = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _RetryHandler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()

    try:
        endpoint = f"http://127.0.0.1:{server.server_address[1]}/run"
        skill = _external_skill("ext-http-context")
        install_state = {
            "permissions_granted": ["data.read"],
            "config": {},
        }
        context = {
            "probe": "from-context",
            "external_executor": {
                "type": "http",
                "endpoint": endpoint,
                "max_retries": 1,
                "retry_backoff_sec": 0.01,
            },
        }

        run = execute_installed_skill(skill=skill, install_state=install_state, context=context)

        assert run["meta"]["execution_mode"] == "external_http"
        assert run["output"]["result"]["echo"] == "from-context"
        posted_context = _RetryHandler.last_payload.get("context", {})
        assert "external_executor" not in posted_context
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_external_skill_reference_sdk_callable_executor(tmp_path):
    module_path = tmp_path / "fake_external_sdk.py"
    module_path.write_text(
        "def run(payload):\n"
        "    return {\n"
        "        'sdk_ok': True,\n"
        "        'echo': payload.get('context', {}).get('probe'),\n"
        "        'external_skill_id': payload.get('skill', {}).get('external_skill_id'),\n"
        "    }\n",
        encoding="utf-8",
    )

    sys.path.insert(0, str(tmp_path))
    sys.modules.pop("fake_external_sdk", None)
    try:
        skill = _external_skill("ext-sdk")
        install_state = {
            "permissions_granted": ["data.read", "shell.exec"],
            "config": {
                "external_skill_id": "vendor/ext-sdk",
                "external_executor": {
                    "type": "sdk",
                    "callable": "fake_external_sdk:run",
                },
            },
        }

        run = execute_installed_skill(skill=skill, install_state=install_state, context={"probe": "hello"})

        assert run["runtime"] == "workflow"
        assert run["meta"]["execution_mode"] == "external_sdk_callable"
        assert run["output"]["executed"] is True
        assert run["output"]["executor_type"] == "sdk"
        assert run["output"]["result"]["sdk_ok"] is True
        assert run["output"]["result"]["echo"] == "hello"
        assert run["output"]["result"]["external_skill_id"] == "vendor/ext-sdk"
    finally:
        if str(tmp_path) in sys.path:
            sys.path.remove(str(tmp_path))
        sys.modules.pop("fake_external_sdk", None)


def test_external_skill_reference_sdk_requires_shell_exec_permission(tmp_path):
    module_path = tmp_path / "fake_external_sdk_perm.py"
    module_path.write_text("def run(payload):\n    return {'ok': True}\n", encoding="utf-8")

    sys.path.insert(0, str(tmp_path))
    sys.modules.pop("fake_external_sdk_perm", None)
    try:
        skill = _external_skill("ext-sdk-perm")
        install_state = {
            "permissions_granted": ["data.read"],
            "config": {
                "external_executor": {
                    "type": "sdk",
                    "callable": "fake_external_sdk_perm:run",
                },
            },
        }

        with pytest.raises(SkillExecutionError, match="shell.exec"):
            execute_installed_skill(skill=skill, install_state=install_state, context={})
    finally:
        if str(tmp_path) in sys.path:
            sys.path.remove(str(tmp_path))
        sys.modules.pop("fake_external_sdk_perm", None)


def test_external_http_executor_respects_host_allowlist(monkeypatch):
    monkeypatch.setenv("DEEPANALYZE_EXTERNAL_EXECUTOR_ALLOWED_HOSTS", "api.example.com,*.trusted.local")

    skill = _external_skill("ext-http-allowlist")
    install_state = {
        "permissions_granted": ["data.read"],
        "config": {
            "external_executor": {
                "type": "http",
                "endpoint": "http://127.0.0.1:8080/run",
            },
        },
    }

    with pytest.raises(SkillExecutionError, match="not allowed"):
        execute_installed_skill(skill=skill, install_state=install_state, context={"probe": "x"})
