"""
Skill runtime execution module.
Provides a lightweight sandboxed runner for marketplace skills.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

from analytics_service import run_analysis_job
from config import SKILL_EXECUTION_TIMEOUT, WORKSPACE_BASE_DIR
from models import AnalyticsJobRunRequest


class SkillExecutionError(Exception):
    """Raised when one marketplace skill fails during execution."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "skill.runtime.error",
        layer: str = "runtime",
        reason_category: str = "runtime_error",
        target_host: str = "",
        attempts: int = 0,
        retry_reasons: Optional[list[str]] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.code = str(code or "skill.runtime.error")
        self.layer = str(layer or "runtime")
        self.reason_category = str(reason_category or "runtime_error")
        self.target_host = str(target_host or "")
        self.attempts = int(attempts or 0)
        self.retry_reasons = [str(item) for item in (retry_reasons or []) if str(item)]
        self.details = dict(details or {})

    def to_audit_meta(self) -> Dict[str, Any]:
        return {
            "error_code": self.code,
            "failure_layer": self.layer,
            "failure_layer_code": f"{self.layer}:{self.code}",
            "failure_reason_category": self.reason_category,
            "target_host": self.target_host,
            "attempts": self.attempts,
            "retry_count": max(0, self.attempts - 1),
            "retry_reason_categories": self.retry_reasons,
            "error_details": self.details,
        }


def _workspace_root() -> str:
    return os.path.abspath(WORKSPACE_BASE_DIR)


def _resolve_workspace_path(path_ref: str) -> str:
    path_ref = str(path_ref or "").strip()
    if not path_ref:
        raise SkillExecutionError("Skill entrypoint path is empty")

    if os.path.isabs(path_ref):
        target = os.path.abspath(path_ref)
    else:
        target = os.path.abspath(os.path.join(_workspace_root(), path_ref))

    root = _workspace_root()
    if target != root and not target.startswith(root + os.sep):
        raise SkillExecutionError("Skill path must stay inside workspace sandbox")
    return target


def _parse_http_endpoint(entrypoint: str) -> str:
    entry = str(entrypoint or "").strip()
    if entry.startswith("http:") and (entry.startswith("http://") or entry.startswith("https://")):
        return entry
    if entry.startswith("http:"):
        return entry.split(":", 1)[1].strip()
    if entry.startswith("https://") or entry.startswith("http://"):
        return entry
    raise SkillExecutionError(
        "HTTP skill entrypoint must be an http(s) URL",
        code="skill.http.invalid_entrypoint",
        layer="http_runtime",
        reason_category="invalid_config",
    )


def _build_skill_error(
    message: str,
    *,
    code: str,
    layer: str,
    reason_category: str,
    target_host: str = "",
    attempts: int = 0,
    retry_reasons: Optional[list[str]] = None,
    details: Optional[Dict[str, Any]] = None,
) -> SkillExecutionError:
    return SkillExecutionError(
        message,
        code=code,
        layer=layer,
        reason_category=reason_category,
        target_host=target_host,
        attempts=attempts,
        retry_reasons=retry_reasons,
        details=details,
    )


def _extract_endpoint_host(endpoint: str) -> str:
    parsed = urllib.parse.urlparse(str(endpoint or ""))
    return str(parsed.hostname or "").strip().lower()


def _classify_retry_reason(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"http_status_{int(exc.code)}"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, socket.timeout):
            return "network_timeout"
        if isinstance(reason, ConnectionRefusedError):
            return "connection_refused"
        return "network_url_error"
    if isinstance(exc, socket.timeout):
        return "network_timeout"
    if isinstance(exc, TimeoutError):
        return "network_timeout"
    return "network_unknown"


def _extract_json_stdout(stdout: str) -> Any:
    text = (stdout or "").strip()
    if not text:
        return {}

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    candidates = [text]
    if lines:
        candidates.append(lines[-1])

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except Exception:
            continue

    return {"stdout": text}


def _run_python_skill(skill: Dict[str, Any], install_state: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    entrypoint = str(skill.get("entrypoint") or "")
    if not entrypoint.startswith("python:"):
        raise SkillExecutionError("Python skill entrypoint must use python:<path/to/script.py>")

    script_ref = entrypoint.split(":", 1)[1].strip()
    script_path = _resolve_workspace_path(script_ref)
    if not script_path.endswith(".py"):
        raise SkillExecutionError("Python skill script must be a .py file")
    if not os.path.isfile(script_path):
        raise SkillExecutionError(f"Python skill script not found: {script_ref}")

    granted_permissions = set(str(p) for p in install_state.get("permissions_granted", []))
    if "shell.exec" not in granted_permissions:
        raise SkillExecutionError("Python runtime requires approved 'shell.exec' permission")

    payload = {
        "skill": {
            "id": skill.get("id"),
            "name": skill.get("name"),
            "version": skill.get("version"),
            "runtime": skill.get("runtime"),
            "entrypoint": skill.get("entrypoint"),
        },
        "config": install_state.get("config") or {},
        "context": context,
    }

    started_at = time.time()
    proc = subprocess.run(
        [sys.executable, script_path],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=int(SKILL_EXECUTION_TIMEOUT),
        cwd=_workspace_root(),
        env={
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "DEEPANALYZE_SKILL_ID": str(skill.get("id") or ""),
        },
        shell=False,
    )
    duration_ms = int((time.time() - started_at) * 1000)

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        raise SkillExecutionError(f"Python skill failed (code={proc.returncode}): {stderr[:800]}")

    parsed = _extract_json_stdout(proc.stdout)
    return {
        "runtime": "python",
        "output": parsed,
        "meta": {
            "duration_ms": duration_ms,
            "script": script_ref,
        },
    }


def _run_http_skill(skill: Dict[str, Any], install_state: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    endpoint = _parse_http_endpoint(str(skill.get("entrypoint") or ""))
    payload = {
        "skill": {
            "id": skill.get("id"),
            "name": skill.get("name"),
            "version": skill.get("version"),
            "runtime": skill.get("runtime"),
        },
        "config": install_state.get("config") or {},
        "context": context,
    }

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )

    started_at = time.time()
    try:
        with urllib.request.urlopen(req, timeout=int(SKILL_EXECUTION_TIMEOUT)) as resp:
            raw = resp.read().decode("utf-8")
    except Exception as exc:
        raise SkillExecutionError(f"HTTP skill request failed: {exc}")

    duration_ms = int((time.time() - started_at) * 1000)
    parsed = _extract_json_stdout(raw)
    return {
        "runtime": "http",
        "output": parsed,
        "meta": {
            "duration_ms": duration_ms,
            "endpoint": endpoint,
        },
    }


def _dataset_id_from_context(context: Dict[str, Any]) -> Optional[str]:
    dataset = context.get("dataset") or {}
    dataset_id = dataset.get("id") or context.get("dataset_id")
    if not dataset_id:
        return None
    return str(dataset_id)


def _external_reference_metadata_output(skill: Dict[str, Any], message: str) -> Dict[str, Any]:
    return {
        "external_reference": True,
        "executed": False,
        "skill_id": skill.get("id"),
        "name": skill.get("name"),
        "description": skill.get("description"),
        "compatibility": skill.get("compatibility", "通用"),
        "install_commands": skill.get("install_commands") or {},
        "requires": skill.get("requires") or [],
        "message": message,
    }


def _normalize_external_executor(
    skill: Dict[str, Any],
    install_state: Dict[str, Any],
    context: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
    context_executor = context.get("external_executor") if isinstance(context.get("external_executor"), dict) else {}
    config_executor = install_config.get("external_executor") if isinstance(install_config.get("external_executor"), dict) else {}

    raw: Dict[str, Any] = {}
    if context_executor:
        raw = dict(context_executor)
    elif config_executor:
        raw = dict(config_executor)
    elif str(context.get("external_http_endpoint") or "").strip() or str(install_config.get("external_http_endpoint") or "").strip():
        raw = {
            "type": "http",
            "endpoint": str(context.get("external_http_endpoint") or install_config.get("external_http_endpoint") or "").strip(),
        }
    elif str(context.get("external_sdk_callable") or "").strip() or str(install_config.get("external_sdk_callable") or "").strip():
        raw = {
            "type": "sdk",
            "callable": str(context.get("external_sdk_callable") or install_config.get("external_sdk_callable") or "").strip(),
        }

    if not raw:
        return None

    normalized = dict(raw)
    executor_type = str(normalized.get("type") or "").strip().lower()
    if not executor_type:
        if str(normalized.get("endpoint") or normalized.get("url") or "").strip():
            executor_type = "http"
        elif str(normalized.get("callable") or normalized.get("script") or "").strip():
            executor_type = "sdk"

    if executor_type not in {"http", "sdk"}:
        raise SkillExecutionError(
            f"Unsupported external executor type for skill {skill.get('id')}: {executor_type or '(empty)'}"
        )

    normalized["type"] = executor_type
    return normalized


def _sanitize_external_context(context: Dict[str, Any]) -> Dict[str, Any]:
    sanitized = dict(context or {})
    sanitized.pop("external_executor", None)
    sanitized.pop("external_http_endpoint", None)
    sanitized.pop("external_sdk_callable", None)
    return sanitized


def _sanitize_external_config(config: Dict[str, Any]) -> Dict[str, Any]:
    sanitized = dict(config or {})
    sanitized.pop("external_executor", None)
    sanitized.pop("external_executor_headers", None)
    return sanitized


def _resolve_executor_headers(headers: Dict[str, Any]) -> Dict[str, str]:
    resolved: Dict[str, str] = {}
    for key, value in headers.items():
        header_key = str(key or "").strip()
        if not header_key:
            continue
        raw_value = str(value or "")
        if raw_value.startswith("${ENV:") and raw_value.endswith("}"):
            env_key = raw_value[6:-1].strip()
            env_val = os.getenv(env_key)
            if env_val is None:
                raise SkillExecutionError(f"Missing environment variable for external executor header: {env_key}")
            resolved[header_key] = env_val
        else:
            resolved[header_key] = raw_value
    return resolved


def _clamp_timeout(value: Any, default_value: int) -> int:
    try:
        timeout = int(value)
    except Exception:
        timeout = int(default_value)
    return max(1, min(timeout, 300))


def _clamp_non_negative_int(value: Any, default_value: int, upper_bound: int) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = int(default_value)
    return max(0, min(parsed, upper_bound))


def _host_matches_rule(hostname: str, rule: str) -> bool:
    host = str(hostname or "").strip().lower()
    matcher = str(rule or "").strip().lower()
    if not host or not matcher:
        return False
    if matcher.startswith("*."):
        suffix = matcher[2:]
        return host == suffix or host.endswith("." + suffix)
    return host == matcher


def _enforce_external_http_allowlist(endpoint: str) -> None:
    policy = str(os.getenv("DEEPANALYZE_EXTERNAL_EXECUTOR_ALLOWED_HOSTS") or "").strip()
    if not policy:
        return

    parsed = urllib.parse.urlparse(endpoint)
    hostname = str(parsed.hostname or "").strip().lower()
    if not hostname:
        raise _build_skill_error(
            "External HTTP executor endpoint is missing hostname",
            code="external.http.invalid_endpoint",
            layer="external_http",
            reason_category="invalid_config",
        )

    allowed_rules = [rule.strip() for rule in policy.split(",") if rule.strip()]
    if any(_host_matches_rule(hostname, rule) for rule in allowed_rules):
        return

    raise _build_skill_error(
        f"External HTTP executor host is not allowed: {hostname}. Set DEEPANALYZE_EXTERNAL_EXECUTOR_ALLOWED_HOSTS to permit it.",
        code="external.http.host_not_allowed",
        layer="external_http_policy",
        reason_category="policy_blocked",
        target_host=hostname,
    )


def _run_external_http_executor(
    skill: Dict[str, Any],
    install_state: Dict[str, Any],
    context: Dict[str, Any],
    executor: Dict[str, Any],
) -> Dict[str, Any]:
    endpoint_ref = str(executor.get("endpoint") or executor.get("url") or "").strip()
    if not endpoint_ref:
        raise _build_skill_error(
            "External HTTP executor requires endpoint or url",
            code="external.http.missing_endpoint",
            layer="external_http",
            reason_category="invalid_config",
        )
    endpoint = _parse_http_endpoint(endpoint_ref)
    _enforce_external_http_allowlist(endpoint)
    target_host = _extract_endpoint_host(endpoint)

    method = str(executor.get("method") or "POST").strip().upper()
    if method != "POST":
        raise _build_skill_error(
            "External HTTP executor currently supports POST only",
            code="external.http.invalid_method",
            layer="external_http",
            reason_category="invalid_config",
            target_host=target_host,
            details={"method": method},
        )

    install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
    external_context = _sanitize_external_context(context)
    external_config = _sanitize_external_config(install_config)
    cfg_headers = install_config.get("external_executor_headers") if isinstance(install_config.get("external_executor_headers"), dict) else {}
    spec_headers = executor.get("headers") if isinstance(executor.get("headers"), dict) else {}
    headers = _resolve_executor_headers({**cfg_headers, **spec_headers})

    payload = {
        "skill": {
            "id": skill.get("id"),
            "name": skill.get("name"),
            "version": skill.get("version"),
            "runtime": skill.get("runtime"),
            "entrypoint": skill.get("entrypoint"),
            "source": skill.get("source"),
            "external_skill_id": (install_config.get("external_skill_id") or skill.get("id")),
        },
        "config": external_config,
        "context": external_context,
    }

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    timeout_sec = _clamp_timeout(executor.get("timeout_sec"), int(SKILL_EXECUTION_TIMEOUT))
    max_retries = _clamp_non_negative_int(executor.get("max_retries"), 0, 4)
    backoff_sec = float(executor.get("retry_backoff_sec") or 0.6)
    backoff_sec = max(0.05, min(backoff_sec, 5.0))

    started_at = time.time()
    attempts = 0
    last_error: Optional[Exception] = None
    retry_reason_categories: list[str] = []
    retryable_http_status = {429, 500, 502, 503, 504}

    while attempts <= max_retries:
        attempts += 1
        req = urllib.request.Request(
            endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                **headers,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw_bytes = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                raw_text = raw_bytes.decode(charset, errors="replace")
                parsed = _extract_json_stdout(raw_text)
                duration_ms = int((time.time() - started_at) * 1000)
                return {
                    "runtime": "workflow",
                    "output": {
                        "external_reference": True,
                        "executed": True,
                        "executor_type": "http",
                        "skill_id": skill.get("id"),
                        "name": skill.get("name"),
                        "result": parsed,
                    },
                    "meta": {
                        "builtin": "external_skill_reference",
                        "execution_mode": "external_http",
                        "endpoint": endpoint,
                        "target_host": target_host,
                        "duration_ms": duration_ms,
                        "attempts": attempts,
                        "retry_count": max(0, attempts - 1),
                        "retry_reason_categories": sorted(set(retry_reason_categories)),
                        "failure_layer_code": "",
                    },
                }
        except urllib.error.HTTPError as exc:
            last_error = exc
            reason_category = _classify_retry_reason(exc)
            retry_reason_categories.append(reason_category)
            if attempts <= max_retries and int(exc.code) in retryable_http_status:
                time.sleep(backoff_sec * attempts)
                continue
            raise _build_skill_error(
                f"External HTTP executor failed: status={exc.code}, endpoint={endpoint}",
                code="external.http.bad_status",
                layer="external_http",
                reason_category=reason_category,
                target_host=target_host,
                attempts=attempts,
                retry_reasons=retry_reason_categories,
                details={"status": int(exc.code), "endpoint": endpoint},
            )
        except Exception as exc:
            last_error = exc
            reason_category = _classify_retry_reason(exc)
            retry_reason_categories.append(reason_category)
            if attempts <= max_retries:
                time.sleep(backoff_sec * attempts)
                continue
            raise _build_skill_error(
                f"External HTTP executor request failed: {exc}",
                code="external.http.request_failed",
                layer="external_http",
                reason_category=reason_category,
                target_host=target_host,
                attempts=attempts,
                retry_reasons=retry_reason_categories,
                details={"endpoint": endpoint},
            )

    raise _build_skill_error(
        f"External HTTP executor failed after retries: {last_error}",
        code="external.http.retry_exhausted",
        layer="external_http",
        reason_category="retry_exhausted",
        target_host=target_host,
        attempts=attempts,
        retry_reasons=retry_reason_categories,
        details={"endpoint": endpoint},
    )


def _run_external_sdk_executor(
    skill: Dict[str, Any],
    install_state: Dict[str, Any],
    context: Dict[str, Any],
    executor: Dict[str, Any],
) -> Dict[str, Any]:
    granted_permissions = set(str(p) for p in install_state.get("permissions_granted", []))
    if "shell.exec" not in granted_permissions:
        raise _build_skill_error(
            "External SDK executor requires approved 'shell.exec' permission",
            code="external.sdk.permission_required",
            layer="external_sdk_policy",
            reason_category="permission_denied",
        )

    install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
    external_context = _sanitize_external_context(context)
    external_config = _sanitize_external_config(install_config)
    payload = {
        "skill": {
            "id": skill.get("id"),
            "name": skill.get("name"),
            "version": skill.get("version"),
            "runtime": skill.get("runtime"),
            "entrypoint": skill.get("entrypoint"),
            "source": skill.get("source"),
            "external_skill_id": (install_config.get("external_skill_id") or skill.get("id")),
        },
        "config": external_config,
        "context": external_context,
    }

    callable_ref = str(executor.get("callable") or "").strip()
    script_ref = str(executor.get("script") or "").strip()
    timeout_sec = _clamp_timeout(executor.get("timeout_sec"), int(SKILL_EXECUTION_TIMEOUT))
    started_at = time.time()

    if callable_ref:
        module_name = ""
        attr_name = ""
        if ":" in callable_ref:
            module_name, attr_name = callable_ref.split(":", 1)
            module_name = module_name.strip()
            attr_name = attr_name.strip()
        else:
            module_name = str(executor.get("module") or "").strip()
            attr_name = callable_ref

        if not module_name or not attr_name:
            raise _build_skill_error(
                "External SDK callable must use module:function format",
                code="external.sdk.invalid_callable",
                layer="external_sdk",
                reason_category="invalid_config",
                details={"callable": callable_ref},
            )

        bridge_script = (
            "import asyncio, importlib, inspect, json, sys\n"
            "module_name = sys.argv[1]\n"
            "attr_name = sys.argv[2]\n"
            "payload = json.load(sys.stdin)\n"
            "try:\n"
            "    module = importlib.import_module(module_name)\n"
            "    target = getattr(module, attr_name)\n"
            "    if not callable(target):\n"
            "        raise TypeError(f'callable_not_callable:{module_name}:{attr_name}')\n"
            "    try:\n"
            "        result = target(payload)\n"
            "    except TypeError:\n"
            "        result = target(skill=payload.get('skill') or {}, config=payload.get('config') or {}, context=payload.get('context') or {})\n"
            "    if inspect.isawaitable(result):\n"
            "        result = asyncio.run(result)\n"
            "    print(json.dumps({'ok': True, 'result': result}, ensure_ascii=False))\n"
            "except Exception as exc:\n"
            "    print(json.dumps({'ok': False, 'error': str(exc), 'error_type': exc.__class__.__name__}, ensure_ascii=False))\n"
            "    sys.exit(2)\n"
        )

        python_path_entries = [str(path) for path in sys.path if isinstance(path, str) and str(path).strip()]
        existing_python_path = str(os.environ.get("PYTHONPATH") or "")
        if existing_python_path:
            python_path_entries.extend(
                [entry for entry in existing_python_path.split(os.pathsep) if str(entry).strip()]
            )
        normalized_python_path = os.pathsep.join(dict.fromkeys(python_path_entries))

        try:
            proc = subprocess.run(
                [sys.executable, "-c", bridge_script, module_name, attr_name],
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                capture_output=True,
                timeout=timeout_sec,
                cwd=_workspace_root(),
                env={
                    **os.environ,
                    "PYTHONUNBUFFERED": "1",
                    "DEEPANALYZE_SKILL_ID": str(skill.get("id") or ""),
                    "PYTHONPATH": normalized_python_path,
                },
                shell=False,
            )
        except subprocess.TimeoutExpired:
            raise _build_skill_error(
                f"External SDK callable timed out after {timeout_sec}s",
                code="external.sdk.timeout",
                layer="external_sdk",
                reason_category="timeout",
                details={"callable": callable_ref, "timeout_sec": timeout_sec},
            )

        raw_stdout = str(proc.stdout or "").strip()
        parsed_stdout: Dict[str, Any] = {}
        if raw_stdout:
            loaded = _extract_json_stdout(raw_stdout)
            parsed_stdout = loaded if isinstance(loaded, dict) else {"result": loaded}

        if proc.returncode != 0:
            error_type = str(parsed_stdout.get("error_type") or "RuntimeError")
            error_text = str(parsed_stdout.get("error") or proc.stderr or "external sdk callable failed")
            raise _build_skill_error(
                f"External SDK callable execution failed: {error_text}",
                code="external.sdk.callable_failed",
                layer="external_sdk",
                reason_category="execution_error",
                details={"callable": callable_ref, "error_type": error_type},
            )

        if not parsed_stdout.get("ok"):
            error_text = str(parsed_stdout.get("error") or "external sdk callable returned non-ok")
            error_type = str(parsed_stdout.get("error_type") or "RuntimeError")
            raise _build_skill_error(
                f"External SDK callable execution failed: {error_text}",
                code="external.sdk.callable_failed",
                layer="external_sdk",
                reason_category="execution_error",
                details={"callable": callable_ref, "error_type": error_type},
            )

        result = parsed_stdout.get("result")

        duration_ms = int((time.time() - started_at) * 1000)
        return {
            "runtime": "workflow",
            "output": {
                "external_reference": True,
                "executed": True,
                "executor_type": "sdk",
                "skill_id": skill.get("id"),
                "name": skill.get("name"),
                "result": result,
            },
            "meta": {
                "builtin": "external_skill_reference",
                "execution_mode": "external_sdk_callable",
                "callable": callable_ref,
                "duration_ms": duration_ms,
                "target_host": "",
                "attempts": 1,
                "retry_count": 0,
                "retry_reason_categories": [],
                "failure_layer_code": "",
                "isolation": "subprocess",
                "timeout_sec": timeout_sec,
            },
        }

    if script_ref:
        script_path = _resolve_workspace_path(script_ref)
        if not script_path.endswith(".py"):
            raise _build_skill_error(
                "External SDK script must be a .py file",
                code="external.sdk.invalid_script",
                layer="external_sdk",
                reason_category="invalid_config",
                details={"script": script_ref},
            )
        if not os.path.isfile(script_path):
            raise _build_skill_error(
                f"External SDK script not found: {script_ref}",
                code="external.sdk.script_not_found",
                layer="external_sdk",
                reason_category="invalid_config",
                details={"script": script_ref},
            )

        try:
            proc = subprocess.run(
                [sys.executable, script_path],
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                capture_output=True,
                timeout=timeout_sec,
                cwd=_workspace_root(),
                env={
                    **os.environ,
                    "PYTHONUNBUFFERED": "1",
                    "DEEPANALYZE_SKILL_ID": str(skill.get("id") or ""),
                },
                shell=False,
            )
        except subprocess.TimeoutExpired:
            raise _build_skill_error(
                f"External SDK script timed out after {timeout_sec}s",
                code="external.sdk.timeout",
                layer="external_sdk",
                reason_category="timeout",
                details={"script": script_ref, "timeout_sec": timeout_sec},
            )

        if proc.returncode != 0:
            stderr = (proc.stderr or "").strip()
            raise _build_skill_error(
                f"External SDK script failed (code={proc.returncode}): {stderr[:800]}",
                code="external.sdk.script_failed",
                layer="external_sdk",
                reason_category="execution_error",
                details={"script": script_ref, "return_code": proc.returncode},
            )

        parsed = _extract_json_stdout(proc.stdout)
        duration_ms = int((time.time() - started_at) * 1000)
        return {
            "runtime": "workflow",
            "output": {
                "external_reference": True,
                "executed": True,
                "executor_type": "sdk",
                "skill_id": skill.get("id"),
                "name": skill.get("name"),
                "result": parsed,
            },
            "meta": {
                "builtin": "external_skill_reference",
                "execution_mode": "external_sdk_script",
                "script": script_ref,
                "duration_ms": duration_ms,
                "target_host": "",
                "attempts": 1,
                "retry_count": 0,
                "retry_reason_categories": [],
                "failure_layer_code": "",
                "isolation": "subprocess",
                "timeout_sec": timeout_sec,
            },
        }

    raise _build_skill_error(
        "External SDK executor requires callable or script",
        code="external.sdk.missing_entry",
        layer="external_sdk",
        reason_category="invalid_config",
    )


def _run_external_skill_reference(
    skill: Dict[str, Any],
    install_state: Dict[str, Any],
    context: Dict[str, Any],
) -> Dict[str, Any]:
    metadata_only_message = (
        "This curated skill is registered and loaded. Configure external_executor in install config/context "
        "to enable real HTTP/SDK execution; otherwise it stays in metadata-only mode."
    )
    executor = _normalize_external_executor(skill=skill, install_state=install_state, context=context)
    if not executor:
        return {
            "runtime": "workflow",
            "output": _external_reference_metadata_output(skill, metadata_only_message),
            "meta": {
                "builtin": "external_skill_reference",
                "execution_mode": "metadata_only",
                "target_host": "",
                "attempts": 0,
                "retry_count": 0,
                "retry_reason_categories": [],
                "failure_layer_code": "",
            },
        }

    if executor.get("type") == "http":
        return _run_external_http_executor(skill=skill, install_state=install_state, context=context, executor=executor)
    if executor.get("type") == "sdk":
        return _run_external_sdk_executor(skill=skill, install_state=install_state, context=context, executor=executor)

    raise SkillExecutionError(f"Unsupported external executor type: {executor.get('type')}")


def _run_workflow_builtin(skill: Dict[str, Any], install_state: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    entrypoint = str(skill.get("entrypoint") or "")
    if not entrypoint.startswith("builtin:"):
        raise SkillExecutionError("Workflow runtime currently supports builtin:<name> entrypoint")

    builtin_name = entrypoint.split(":", 1)[1].strip()
    dataset_id = _dataset_id_from_context(context)

    if builtin_name == "data_quality_check":
        if not dataset_id:
            raise SkillExecutionError("builtin:data_quality_check requires dataset_id")
        job = run_analysis_job(AnalyticsJobRunRequest(dataset_id=dataset_id, depth="shallow"))
        return {
            "runtime": "workflow",
            "output": {
                "quality": job.get("result", {}).get("quality", {}),
                "job_id": job.get("id"),
            },
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "trend_analysis":
        if not dataset_id:
            raise SkillExecutionError("builtin:trend_analysis requires dataset_id")
        constraints = context.get("constraints") or {}
        job = run_analysis_job(
            AnalyticsJobRunRequest(
                dataset_id=dataset_id,
                depth=str(context.get("preferred_depth") or "standard"),
                group_by=constraints.get("group_by", []),
                time_column=constraints.get("time_column"),
                target_column=constraints.get("target_column"),
                top_n_categories=int(constraints.get("top_n_categories", 10)),
            )
        )
        return {
            "runtime": "workflow",
            "output": {
                "job_id": job.get("id"),
                "status": job.get("status"),
                "summary": {
                    "report_markdown": job.get("result", {}).get("report_markdown", ""),
                    "quality": job.get("result", {}).get("quality", {}),
                },
            },
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "report_publisher":
        report_text = (
            context.get("previous_result", {})
            .get("summary_report_markdown")
            or context.get("previous_result", {})
            .get("core_analysis_job", {})
            .get("result", {})
            .get("report_markdown", "")
        )
        return {
            "runtime": "workflow",
            "output": {
                "published": bool(report_text),
                "report_length": len(report_text),
            },
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "gov_style_pdf_exporter":
        return {
            "runtime": "workflow",
            "output": {
                "delivery_style": "gov-formal-pdf",
                "layout_rules": [
                    "封面、副标题与分析说明使用正式公文风样式",
                    "去除重复图题、冗余 Markdown 标记与模板占位符",
                    "在最终 PDF 中保留结论、证据链和边界说明",
                ],
                "execution_note": "该技能用于正式 PDF 交付编排；实际导出由主报告链路完成。",
            },
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "customs_risk_analysis_skill":
        from local_skills.customs_risk_analysis_skill import run_customs_risk_analysis_skill

        install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
        output = run_customs_risk_analysis_skill(context=context, config=install_config)
        return {
            "runtime": "workflow",
            "output": output,
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "maxcompute_odps_analysis_skill":
        from local_skills.maxcompute_odps_analysis_skill import run_maxcompute_odps_analysis_skill

        install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
        output = run_maxcompute_odps_analysis_skill(context=context, config=install_config)
        return {
            "runtime": "workflow",
            "output": output,
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "risk_top3_selector":
        install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
        ranking_dimensions = install_config.get("ranking_dimensions") if isinstance(install_config.get("ranking_dimensions"), list) else []
        if not ranking_dimensions:
            ranking_dimensions = ["异常频次", "金额偏离", "品类/归类异常", "时序波动", "关联企业画像"]
        raw_top_k = install_config.get("top_k") or context.get("top_k") or 3
        try:
            top_k = max(1, min(int(raw_top_k), 10))
        except Exception:
            top_k = 3
        return {
            "runtime": "workflow",
            "output": {
                "top_k": top_k,
                "ranking_dimensions": ranking_dimensions,
                "risk_signals": [
                    "单价/总价异常偏离",
                    "同企业或关联企业短期集中波动",
                    "HS 编码、监管证件或贸易方式切换异常",
                    "报关时点与申报行为不匹配",
                ],
                "review_checklist": [
                    "先按多维指标给候选对象打分并排序",
                    "复核排名前列对象的样本明细与同群体对比",
                    "输出优先核查名单、证据来源和下一步动作",
                ],
                "context_goal": str(context.get("goal") or context.get("task") or context.get("question") or "").strip(),
            },
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "evidence_chain_builder":
        install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
        sections = install_config.get("sections") if isinstance(install_config.get("sections"), list) else []
        if not sections:
            sections = ["风险现象", "验证动作", "证据载体", "业务解释", "结论边界", "下一步核查"]
        include_boundary_check = bool(install_config.get("include_boundary_check", True))
        chain_nodes = [
            {"section": "风险现象", "prompt": "明确异常对象、异常口径和触发阈值。"},
            {"section": "验证动作", "prompt": "列出执行过的 SQL、样本抽查、图表对比和规则比对动作。"},
            {"section": "证据载体", "prompt": "对应到表格、图表、样本文件和规则依据。"},
            {"section": "业务解释", "prompt": "解释异常与业务流程、政策制度或历史行为的关系。"},
            {"section": "下一步核查", "prompt": "给出需要补充的数据、人工复核点和优先级。"},
        ]
        if include_boundary_check:
            chain_nodes.insert(4, {"section": "结论边界", "prompt": "说明当前证据能支持什么，不能直接外推什么。"})
        return {
            "runtime": "workflow",
            "output": {
                "sections": sections,
                "chain_nodes": chain_nodes,
                "assembly_principles": [
                    "每个结论都要能回溯到分析动作和证据载体",
                    "先写事实，再写解释，最后写结论边界",
                    "避免只有观点没有样本、图表或规则依据",
                ],
                "context_goal": str(context.get("goal") or context.get("task") or context.get("question") or "").strip(),
            },
            "meta": {
                "builtin": builtin_name,
            },
        }

    if builtin_name == "external_skill_reference":
        return _run_external_skill_reference(skill=skill, install_state=install_state, context=context)

    raise SkillExecutionError(f"Unsupported workflow builtin: {builtin_name}")


def execute_installed_skill(skill: Dict[str, Any], install_state: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one installed skill and return structured runtime output."""
    required_permissions = set(str(p) for p in skill.get("permissions", []))
    granted_permissions = set(str(p) for p in install_state.get("permissions_granted", []))
    missing_permissions = sorted(required_permissions - granted_permissions)
    if missing_permissions:
        raise SkillExecutionError(
            f"Missing granted permissions for skill {skill.get('id')}: {', '.join(missing_permissions)}"
        )

    runtime = str(skill.get("runtime") or "python").strip()
    if runtime == "python":
        return _run_python_skill(skill=skill, install_state=install_state, context=context)
    if runtime == "http":
        return _run_http_skill(skill=skill, install_state=install_state, context=context)
    if runtime == "workflow":
        return _run_workflow_builtin(skill=skill, install_state=install_state, context=context)

    raise SkillExecutionError(f"Unsupported skill runtime: {runtime}")
