"""Authenticated model references; credentials and resource routing stay in Hub."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
import time
from typing import Callable, Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

import hub_resources
from business_knowledge.api_limits import make_rate_limiter
from hub_verification_store import (VerificationBusyError, VerificationStoreError,
                                    read_verification, verification_slot, write_verification)

LOGGER = logging.getLogger(__name__)
MODEL_TASKS = ("analysis", "chat", "parser")
PREFERENCES_FILE = "hub_resource_preferences.json"
RESOURCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_PREFERENCES_LOCK = Lock()
_root_for_user: Callable[[str], Path] = lambda owner: Path(__file__).parent / "configs" / owner
MODEL_REQUEST_MAX_BYTES = 4096
MODEL_TEST_MAX_TOKENS = 512
MODEL_TEST_MAX_PROVIDER_CANDIDATES = 4
MODEL_TEST_DETAIL_TIMEOUT = 5


@dataclass(frozen=True)
class HubModelBodyLimitMiddleware:
    """Bound actual JSON bytes before framework parsing, including chunked bodies."""
    app: ASGIApp

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        protected = any(path == prefix or path.startswith(prefix + "/") for prefix in (
            "/api/resource-connections/models", "/v1/resource-connections/models"))
        if scope["type"] != "http" or not protected or scope.get("method") not in {"PUT", "POST"}:
            return await self.app(scope, receive, send)
        length = next((value for key, value in scope.get("headers", ()) if key.lower() == b"content-length"), None)
        try:
            invalid = length is not None and (len(length) > 16 or int(length) < 0)
            too_large = length is not None and int(length) > MODEL_REQUEST_MAX_BYTES
        except ValueError:
            invalid, too_large = True, False
        if invalid or too_large:
            return await JSONResponse({"detail": "模型选择请求长度无效或超过 4 KiB。"},
                                      status_code=413 if too_large else 400)(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MODEL_REQUEST_MAX_BYTES:
                    raise HTTPException(413, "模型选择请求超过 4 KiB。")
            return message
        return await self.app(scope, limited_receive, send)


class ModelSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Literal["analysis", "chat", "parser"]
    resource_id: StrictStr = Field(default="", max_length=128, pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9_.:-]*$")


def _read_preferences(root: Path) -> dict:
    path = root / PREFERENCES_FILE
    if not path.exists():
        return {}
    try:
        if path.stat().st_size > 64 * 1024:
            raise ValueError("preferences exceed limit")
        value = json.loads(path.read_text(encoding="utf-8"))
        selections = value.get("model_resources", {}) if isinstance(value, dict) else None
        if not isinstance(value, dict) or not isinstance(selections, dict):
            raise ValueError("invalid preferences")
        if any(task not in MODEL_TASKS or not isinstance(resource, str)
               or (resource and not RESOURCE_ID.fullmatch(resource)) for task, resource in selections.items()):
            raise ValueError("invalid model resource reference")
        return value
    except (OSError, ValueError) as error:
        raise ValueError("Hub 模型选择配置无法读取，请检查账户配置文件。") from error


def _save_preference(root: Path, task: str, resource_id: str) -> None:
    with _PREFERENCES_LOCK:
        current = _read_preferences(root)
        updated = {**current, "model_resources": {**current.get("model_resources", {}), task: resource_id}}
        root.mkdir(parents=True, exist_ok=True)
        temporary: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root,
                                             prefix=".hub-model-", suffix=".tmp", delete=False) as handle:
                temporary = handle.name
                json.dump(updated, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            Path(temporary).replace(root / PREFERENCES_FILE)
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)


def _safe_resource(raw: dict) -> dict:
    health = raw.get("health")
    return {"resource_id": str(raw.get("resource_id") or ""),
            "resource_name": str(raw.get("resource_name") or ""),
            "model_name": str(raw.get("model_name") or ""),
            "eligible": raw.get("eligible") is True,
            "health": health if health in {"healthy", "degraded", "unhealthy", "unknown"} else "unknown",
            "reason": str(raw.get("reason") or "")[:300]}


def _detail_reader(timeout=15):
    cache = {}

    def read(resource_id):
        nonlocal cache
        if not RESOURCE_ID.fullmatch(resource_id):
            raise ValueError("invalid model resource reference")
        if resource_id not in cache:
            try:
                detail = hub_resources.get_hub(timeout=timeout)._request("GET", "/resources/" + quote(resource_id, safe=""))
                valid = isinstance(detail, dict) and detail.get("id") == resource_id and detail.get("resource_type") == "llm"
                cache = {**cache, resource_id: detail if valid else None}
            except Exception:
                cache = {**cache, resource_id: None}
        if cache[resource_id] is None:
            raise RuntimeError("Hub 模型配置身份暂不可读取，请刷新后重试。")
        return cache[resource_id]
    return read


def _catalog_resource(raw: dict, plan: dict, read_detail) -> dict:
    resource = _safe_resource(raw)
    try:
        detail = read_detail(resource["resource_id"])
        revision = plan.get("configuration_fingerprint")
        if not revision or detail.get("model_name") != resource["model_name"]:
            raise ValueError("model configuration revision is unavailable or changed")
        fields = ("model_name", "base_url", "provider_id", "provider_type", "credential_id", "config")
        identity = {**{key: detail.get(key) for key in fields}, "route_revision": revision}
        digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        return {**resource, "configuration_identity": "sha256:" + digest}
    except Exception:
        return {**resource, "configuration_identity": "",
                "verification_error": "当前模型配置身份未知，不能沿用历史验证，请检查 Hub 后刷新。"}


def _plan(task: str) -> dict:
    try:
        plan = hub_resources.get_hub(timeout=15).resolve("llm.chat", task=task)
    except Exception:
        raise RuntimeError("Hub 模型路由暂不可用，请检查服务与项目绑定。") from None
    if not isinstance(plan, dict) or not isinstance(plan.get("candidates"), list):
        raise ValueError("invalid Hub model catalog")
    return plan


def _validate_selection(task: str, resource_id: str, plan: Optional[dict] = None) -> dict:
    selected_plan = plan if plan is not None else _plan(task)
    candidate = next((row for row in selected_plan["candidates"]
                      if isinstance(row, dict) and row.get("resource_id") == resource_id), None)
    if candidate is None or candidate.get("eligible") is not True:
        raise ValueError("所选 Hub 模型已失效或不可用，请刷新并重新选择；不会自动切换其他模型。")
    return _safe_resource(candidate)


def runtime_model_provider(owner: str, task: str = "analysis", *, root_for_user=None) -> dict:
    """Load only authenticated owner preferences, revalidating explicit selections."""
    if task not in MODEL_TASKS:
        raise ValueError("不支持的 Hub 模型任务。")
    if not owner or Path(owner).name != owner or owner in {".", ".."}:
        raise ValueError("模型配置需要已认证账户。")
    root = Path((root_for_user or _root_for_user)(owner))
    resource = _read_preferences(root).get("model_resources", {}).get(task, "")
    if resource:
        _validate_selection(task, resource)
    return {"id": "hub-route", "providerType": "hub", "model": "hub-route",
            "hub_resource_id": resource, "hub_task": task, "baseUrl": "hub://router",
            "apiKey": "", "headers": {}}


def model_catalog(root: Path) -> dict:
    preferences = _read_preferences(root).get("model_resources", {})
    read_detail = _detail_reader()
    roles = {}
    for task in MODEL_TASKS:
        selected = preferences.get(task, "")
        try:
            plan = _plan(task)
            resources = [_catalog_resource(raw, plan, read_detail) for raw in plan["candidates"] if isinstance(raw, dict)]
            primary_id = (plan.get("primary") or {}).get("resource_id")
            primary = next((row for row in resources if row["resource_id"] == primary_id), None)
            current = next((row for row in resources if row["resource_id"] == selected), None) if selected else primary
            verification, history_warning = _last_verification(root, task, current)
            roles = {**roles, task: {"resources": resources, "primary": primary,
                                      "selected_resource_id": selected, "last_verification": verification,
                                      "verification_error": history_warning or (current or {}).get("verification_error", "")}}
        except Exception:
            LOGGER.warning("Hub model route lookup failed for task %s", task)
            roles = {**roles, task: {"resources": [], "primary": None,
                                      "selected_resource_id": selected, "last_verification": None,
                                      "error": "Hub 模型路由暂不可用，请检查服务、项目绑定与资源健康状态。"}}
    return {"success": True, "roles": roles}


def _last_verification(root: Path, task: str, current: Optional[dict]):
    if not current or not current.get("eligible") or not current.get("configuration_identity"):
        return None, ""
    try:
        return read_verification(root, "llm.chat", task, current["resource_id"], current["configuration_identity"]), ""
    except VerificationStoreError:
        LOGGER.warning("Hub model verification history unavailable for task %s", task)
        return None, "最近验证历史无法读取，请检查账户存储；实时模型与健康状态仍正常展示，原历史文件未改动。"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _disable_test_thinking(plan: dict, resource_id: str, read_detail) -> bool:
    """Use provider-specific options only when every possible recipient supports them."""
    candidates = [row for row in plan.get("candidates", []) if isinstance(row, dict)
                  and row.get("eligible") is True
                  and (not resource_id or row.get("resource_id") == resource_id)]
    if not candidates or len(candidates) > MODEL_TEST_MAX_PROVIDER_CANDIDATES:
        return False
    try:
        return all(_test_provider_supports_disabled_thinking(row, read_detail) for row in candidates)
    except (KeyError, ValueError, RuntimeError):
        return False


def _test_provider_supports_disabled_thinking(candidate: dict, read_detail) -> bool:
    detail = read_detail(candidate["resource_id"])
    if detail.get("model_name") != candidate.get("model_name"):
        return False
    return detail.get("provider_type") == "zhipu" or (
        detail.get("provider_type") == "deepseek" and detail.get("model_name") == "deepseek-flash")


def _model_response(task: str, resource_id: str, *, disable_thinking: bool = False):
    parameters = {"thinking": {"type": "disabled"}} if disable_thinking else {}
    return hub_resources.openai_client(task=task, resource_id=resource_id,
        purpose="test", timeout=60).chat.completions.create(
            model="hub-route", messages=[{"role": "user", "content": "Reply OK."}],
            max_tokens=MODEL_TEST_MAX_TOKENS, **parameters)


def _invocation_error(error: Exception) -> tuple[str, str, str]:
    """Classify errors without returning arbitrary upstream messages or credentials."""
    message = str(error)
    match = re.match(r"^Hub HTTP (\d{3}):", message)
    status = int(match.group(1)) if match else 0
    if status in (401, 403):
        return "HUB_AUTH_FAILED", "Hub 拒绝了本应用的模型调用。", "请检查本应用在 Hub 的身份与授权。"
    if status == 429:
        return "HUB_RATE_LIMIT", "Hub 模型调用受到限流。", "请稍后重试，并检查 Hub 的限额与调用记录。"
    if message.startswith("Cannot connect to Hub;"):
        return "HUB_UNAVAILABLE", "无法连接 Hub 模型服务。", "请检查 Hub 服务和本机网络连接。"
    return "HUB_INVOCATION_FAILED", "Hub 模型测试调用失败。", "请检查 Hub 调用记录与对应资源的状态。"


def _safe_trace(value) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) else ""


class ModelTestResponseError(ValueError):
    def __init__(self, code: str, message: str, hint: str):
        super().__init__(message)
        self.code, self.public_message, self.hint = code, message, hint


def _failed_test(record: dict, stage: str, error: Exception) -> dict:
    if stage == "invocation" and getattr(error, "hub_empty_response", False) is True:
        trace = _safe_trace(getattr(error, "hub_trace_id", ""))
        reason = getattr(error, "hub_finish_reason", "")
        code, message = "EMPTY_MODEL_RESPONSE", "Hub 已返回，但模型没有输出可用正文。"
        hint = ("模型输出长度不足，请检查推理设置或稍后重试。" if reason == "length"
                else "请检查模型输出与 Hub 调用记录后重试。")
        checks = [*record["checks"], {"stage": "invocation", "status": "passed", "message": "Hub 已返回测试响应。"}]
        stage = "response"
    elif stage == "response" and isinstance(error, ModelTestResponseError):
        code, message, hint = error.code, error.public_message, error.hint
        trace, checks = "", record["checks"]
    elif stage == "invocation":
        code, message, hint = _invocation_error(error)
        trace, checks = "", record["checks"]
    else:
        code = "HUB_ROUTE_UNAVAILABLE" if stage == "route" else "HUB_RESPONSE_MISMATCH"
        message = {"route": "所选 Hub 模型路由不可用。", "response": "模型返回的资源、模型或 Trace 未通过一致性验证。"}[stage]
        hint, trace, checks = "请刷新模型目录，检查项目任务绑定与模型健康状态后重试。", "", record["checks"]
    check = {"stage": stage, "status": "failed", "message": message, "repair_hint": hint, "error_code": code}
    return {**record, "error_code": code, "message": message, "suggestion": hint,
            **({"trace_id": trace} if trace else {}), "checks": [*checks, check]}


def _test_resource(plan: dict, resource_id: str, read_detail) -> dict:
    candidate = next((row for row in plan["candidates"] if row.get("resource_id") == resource_id), None)
    if candidate is None or candidate.get("eligible") is not True:
        raise ValueError("Hub model verification resource is not an eligible candidate")
    return _catalog_resource(candidate, plan, read_detail)


def _response_evidence(response, plan: dict, requested: str, read_detail) -> dict:
    resource = str(getattr(response, "hub_resource_id", "") or "")
    model = str(getattr(response, "hub_actual_model", "") or "")
    trace = _safe_trace(getattr(response, "hub_trace_id", ""))
    raw = next((row for row in plan["candidates"] if row.get("resource_id") == resource), None)
    choices = getattr(response, "choices", None)
    choice = choices[0] if choices else None
    message = getattr(choice, "message", None)
    content = getattr(message, "content", None)
    reason = getattr(choice, "finish_reason", None)
    if getattr(message, "refusal", None) or reason == "content_filter":
        raise ModelTestResponseError("MODEL_RESPONSE_REFUSED", "模型拒绝或过滤了测试请求。", "请检查模型服务的安全设置与调用记录。")
    if reason == "length":
        raise ModelTestResponseError("MODEL_RESPONSE_TRUNCATED", "模型测试正文因输出长度限制而截断。", "请检查模型推理和输出预算设置。")
    if not isinstance(content, str) or not content.strip():
        raise ModelTestResponseError("EMPTY_MODEL_RESPONSE", "Hub 已返回，但模型没有输出可用正文。", "请检查模型输出与 Hub 调用记录后重试。")
    if (not raw or raw.get("eligible") is not True or not trace
            or raw.get("model_name") != model or (requested and requested != resource)):
        raise ValueError("Hub model verification response does not match its routed resource")
    candidate = _test_resource(plan, resource, read_detail)
    if not candidate.get("configuration_identity"):
        raise ValueError("Hub model verification configuration is unavailable")
    return {"resource_id": resource, "resource_name": candidate.get("resource_name", ""),
            "configuration_identity": candidate["configuration_identity"], "actual_model": model, "trace_id": trace}


def _actual_default_resource(record: dict, plan: dict, read_detail, resource_id, model) -> dict:
    """Associate an unpinned result only with the matching actual eligible resource."""
    unknown = {**record, "resource_id": "", "resource_name": "", "configuration_identity": ""}
    if not isinstance(resource_id, str) or not RESOURCE_ID.fullmatch(resource_id):
        return unknown
    candidate = next((row for row in plan.get("candidates", []) if isinstance(row, dict)
                      and row.get("resource_id") == resource_id and row.get("eligible") is True), None)
    if not candidate or not isinstance(model, str) or candidate.get("model_name") != model:
        return unknown
    try:
        actual = _test_resource(plan, resource_id, read_detail)
        if not actual.get("configuration_identity"):
            return unknown
        return {**record, "resource_id": resource_id, "resource_name": actual.get("resource_name", ""),
                "configuration_identity": actual["configuration_identity"]}
    except (RuntimeError, ValueError, KeyError):
        return unknown


def _run_test(task: str, resource_id: str) -> dict:
    started, clock_start = _utc_now(), time.monotonic()
    record = {"capability": "llm.chat", "task": task, "resource_id": resource_id,
              "configuration_identity": "", "started_at": started, "status": "failed", "checks": []}
    stage, http_status = "route", 502
    try:
        plan = _plan(task)
        read_detail = _detail_reader(timeout=MODEL_TEST_DETAIL_TIMEOUT)
        current_id = resource_id or (plan.get("primary") or {}).get("resource_id")
        current = _test_resource(plan, current_id, read_detail)
        if current:
            record = {**record, "resource_id": current["resource_id"], "resource_name": current.get("resource_name", ""),
                      "configuration_identity": current["configuration_identity"]}
        if not current or not current.get("configuration_identity"):
            raise RuntimeError("Hub model configuration identity is unavailable")
        record = {**record, "checks": [{"stage": stage, "status": "passed", "message": "当前任务的 Hub 模型路由可用。"}]}
        stage = "invocation"
        response = _model_response(task, resource_id,
                                   disable_thinking=_disable_test_thinking(plan, resource_id, read_detail))
        if not resource_id:
            record = _actual_default_resource(record, plan, read_detail,
                getattr(response, "hub_resource_id", ""), getattr(response, "hub_actual_model", ""))
        record = {**record, "checks": [*record["checks"], {"stage": stage, "status": "passed", "message": "已完成一次 purpose=test 的模型调用。"}]}
        trace = _safe_trace(getattr(response, "hub_trace_id", ""))
        if trace:
            record = {**record, "trace_id": trace}
        stage = "response"
        evidence = _response_evidence(response, plan, resource_id, read_detail)
        record = {**record, **evidence, "status": "passed", "message": "Hub 模型测试调用成功。",
                  "checks": [*record["checks"], {"stage": stage, "status": "passed", "message": "正文、实际模型、资源与 Trace 已核验。"}]}
        if not resource_id and evidence["resource_id"] != (plan.get("primary") or {}).get("resource_id"):
            record = {**record, "message": "Hub 默认路由通过备选模型完成测试；主模型尚未通过本次调用验证。"}
        http_status = 200
    except Exception as error:
        http_status = 409 if stage == "route" and isinstance(error, ValueError) else 502
        if stage == "invocation" and not resource_id:
            record = _actual_default_resource(record, plan, read_detail,
                getattr(error, "hub_resource_id", ""), getattr(error, "hub_actual_model", ""))
        record = _failed_test(record, stage, error)
    return {"success": http_status == 200, "http_status": http_status,
            "verification": {**record, "tested_at": _utc_now(), "latency_ms": int((time.monotonic() - clock_start) * 1000)}}


def _verify_and_record(root: Path, task: str, resource_id: str) -> dict:
    with verification_slot(root):
        result = _run_test(task, resource_id)
        record = result["verification"]
        try:
            record = write_verification(root, record)
        except VerificationStoreError:
            LOGGER.warning("Hub model verification could not be saved for task %s", task)
            record = {**record, "status": "partial" if result["success"] else "failed",
                      "suggestion": "本次验证记录无法保存，请检查账户存储空间、权限和验证历史文件。",
                      "checks": [*record["checks"], {"stage": "persistence", "status": "failed", "message": "验证记录未保存。"}]}
        return {**result, "verification": record, "message": record["message"],
                **{key: record.get(key) for key in ("resource_id", "actual_model", "trace_id", "tested_at", "latency_ms")}}


async def _test_request(root: Path, body: ModelSelection):
    try:
        result = await asyncio.to_thread(_verify_and_record, root, body.task, body.resource_id)
    except VerificationBusyError as error:
        raise HTTPException(409, {"message": str(error)}) from None
    if not result["success"]:
        raise HTTPException(result["http_status"], {"message": result["message"], "verification": result["verification"]})
    return {key: value for key, value in result.items() if key != "http_status"}


def _authenticated_owner(resolve_user, rate_limit):
    def owner(request: Request) -> str:
        user = resolve_user(request)
        if not user:
            raise HTTPException(401, "请先登录。")
        rate_limit(user, 90)
        return user
    return owner


def create_router(root_for_user, resolve_user) -> APIRouter:
    global _root_for_user
    _root_for_user = root_for_user
    router = APIRouter(prefix="/api/resource-connections/models", tags=["resource-connections"])
    rate_limit = make_rate_limiter()

    owner = _authenticated_owner(resolve_user, rate_limit)

    @router.get("")
    async def catalog(user: str = Depends(owner)):
        try:
            return await asyncio.to_thread(model_catalog, Path(root_for_user(user)))
        except ValueError as error:
            raise HTTPException(503, str(error)) from None

    @router.put("")
    async def select(body: ModelSelection, user: str = Depends(owner)):
        if body.resource_id:
            try:
                await asyncio.to_thread(_validate_selection, body.task, body.resource_id)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
            except Exception:
                raise HTTPException(503, "Hub 暂不可用，模型选择未保存。") from None
        try:
            await asyncio.to_thread(_save_preference, Path(root_for_user(user)), body.task, body.resource_id)
        except (ValueError, OSError):
            raise HTTPException(503, "Hub 模型选择无法保存，请检查账户配置文件。") from None
        return {"success": True, "task": body.task, "selected_resource_id": body.resource_id}

    @router.post("/test")
    async def test(body: ModelSelection, user: str = Depends(owner)):
        rate_limit("test:" + user, 4)
        return await _test_request(Path(root_for_user(user)), body)

    return router
