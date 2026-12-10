"""管理接口的公共部分：鉴权包装、请求与响应辅助、错误类型。"""
from __future__ import annotations

import json
import logging
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .admin_auth import SESSION_COOKIE, AdminAuthError
from .agent_bridge import AgentError
from .jsonstore import StateFileError
from .services import Services
from .settings import SettingsError
from .tokens import TokenStoreError

LOG = logging.getLogger(__name__)

# 写操作必须带这个请求头：跨站表单无法设置自定义请求头，配合 SameSite=Strict 的会话 Cookie 阻断 CSRF。
WRITE_HEADER = "x-requested-with"
WRITE_HEADER_VALUE = "deepanalyze-mcp"
MAX_JSON_BYTES = 1024 * 1024
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class ApiError(ValueError):
    """请求内容无效；消息直接展示给管理页。"""


class BackendUnavailable(RuntimeError):
    """应用后端未加载（诊断模式或加载失败）。"""


def error_response(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, headers=SECURITY_HEADERS)


def json_response(payload: dict[str, Any], status: int = 200) -> JSONResponse:
    return JSONResponse(payload, status_code=status, headers=SECURITY_HEADERS)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "")


def is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    return (forwarded or request.url.scheme) == "https"


def same_origin(request: Request) -> bool:
    """A browser-supplied Origin must match the address the page was opened on."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    scheme = "https" if is_https(request) else "http"
    return origin.rstrip("/") == f"{scheme}://{request.headers.get('host', '')}"


def session_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return request.cookies.get(SESSION_COOKIE, "")


async def read_json(request: Request) -> dict:
    body = await request.body()
    if len(body) > MAX_JSON_BYTES:
        raise ApiError("请求体过大。")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise ApiError("请求体不是有效的 JSON。") from None
    if not isinstance(payload, dict):
        raise ApiError("请求体必须是 JSON 对象。")
    return payload


def login_failure(failure: AdminAuthError) -> JSONResponse:
    from .admin_auth import LoginThrottled

    return error_response(429 if isinstance(failure, LoginThrottled) else 400, str(failure))


def protected(handler):
    """Require an admin session; additionally verify origin and header on writes."""
    async def wrapped(request: Request) -> Response:
        services: Services = request.app.state.services
        if not await run_in_threadpool(services.admin.verify_session, session_token(request)):
            return error_response(401, "请先登录管理页。")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get(WRITE_HEADER) != WRITE_HEADER_VALUE:
                return error_response(403, "缺少请求头校验，请从管理页发起操作。")
            if not same_origin(request):
                return error_response(403, "请求来源与当前地址不一致，已拒绝。")
        try:
            return await handler(request)
        except (SettingsError, AdminAuthError, TokenStoreError, StateFileError, AgentError, ValueError) as failure:
            return error_response(400, str(failure))
        except BackendUnavailable as failure:
            return error_response(503, str(failure))
        except Exception:
            LOG.exception("管理接口处理失败：%s %s", request.method, request.url.path)
            return error_response(500, "服务内部错误，请查看服务日志。")
    return wrapped
