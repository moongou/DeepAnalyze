"""管理接口与管理页静态文件：仅限管理员会话，与 /mcp 的访问令牌互不相通。"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import signal
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.routing import Route

from . import SERVICE_NAME, package_version
from .admin_auth import SESSION_COOKIE
from .admin_common import (
    SECURITY_HEADERS, client_ip, is_https, json_response, login_failure, protected, read_json, session_token,
)
from .admin_config_api import create_config_routes
from .admin_runs_api import create_run_routes
from .jsonstore import StateFileError
from .services import Services
from .settings import external_base_url
from .tokens import TokenStoreError

LOG = logging.getLogger(__name__)
LOG_FILENAME = "mcp-service.log"
# 单次读取的日志尾部上限，避免把整个日志文件读入内存。
LOG_TAIL_BYTES = 256 * 1024
PAGE_HEADERS = {
    **SECURITY_HEADERS,
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


async def _tail_lines(path: Path, lines: int) -> list[str]:
    if not path.is_file():
        return []

    def read() -> list[str]:
        with open(path, "rb") as handle:
            handle.seek(max(0, path.stat().st_size - LOG_TAIL_BYTES))
            return handle.read().decode("utf-8", errors="replace").splitlines()[-lines:]

    return await run_in_threadpool(read)


def create_admin_routes(services: Services, web_dir: Path) -> list[Route]:
    web_dir = Path(web_dir)

    # ---- 无需登录：首次设置与登录 ----

    async def state(request: Request) -> Response:
        configured = await run_in_threadpool(services.admin.is_configured)
        return json_response({"configured": configured, "service": SERVICE_NAME, "version": package_version()})

    async def setup(request: Request) -> Response:
        try:
            payload = await read_json(request)
            await run_in_threadpool(services.admin.complete_setup, payload.get("setup_token"), payload.get("password"))
        except (StateFileError, ValueError, RuntimeError) as failure:
            return login_failure(failure)
        LOG.info("管理员口令已完成首次设置")
        return json_response({"ok": True})

    async def login(request: Request) -> Response:
        try:
            payload = await read_json(request)
            token = await run_in_threadpool(services.admin.login, payload.get("password"), client_ip(request))
        except (StateFileError, ValueError, RuntimeError) as failure:
            return login_failure(failure)
        response = json_response({"ok": True})
        response.set_cookie(
            SESSION_COOKIE, token, max_age=None, httponly=True, samesite="strict",
            secure=is_https(request), path="/",
        )
        return response

    @protected
    async def logout(request: Request) -> Response:
        await run_in_threadpool(services.admin.revoke_session, session_token(request))
        response = json_response({"ok": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @protected
    async def session(request: Request) -> Response:
        return json_response({"authenticated": True})

    # ---- 概览、配置、令牌 ----

    @protected
    async def overview(request: Request) -> Response:
        settings = services.settings
        base = external_base_url(request.headers, settings)
        usage = await run_in_threadpool(shutil.disk_usage, settings.data_dir)
        tokens = await run_in_threadpool(services.tokens.list)
        return json_response({
            "service": SERVICE_NAME,
            "version": package_version(),
            "uptime_seconds": int(time.time() - services.started_at),
            "agent_ready": services.agent is not None,
            "owner": settings.owner,
            "listen": {"host": settings.host, "port": settings.port, "admin_port": settings.admin_port},
            "connection": {
                "base_url": base,
                "mcp_url": f"{base.rstrip('/')}/mcp" if base else "",
                "mcp_path": "/mcp",
                "transport": "streamable-http",
                "public_base_url_configured": bool(settings.public_base_url),
            },
            "data_dir": settings.data_dir,
            "container": services.settings_store.container_mode(),
            "disk": {"total": usage.total, "used": usage.used, "free": usage.free},
            "tokens": sum(1 for record in tokens if not record.get("revoked_at")),
            "runs": services.runs.summary() if services.runs else {"active": 0, "total": 0},
            "restart_pending": list(services.settings_store.restart_pending()),
        })

    @protected
    async def get_settings(request: Request) -> Response:
        return json_response(services.settings_store.public_state())

    @protected
    async def put_settings(request: Request) -> Response:
        changes = await read_json(request)
        _effective, changed = await run_in_threadpool(services.settings_store.update, changes)
        LOG.info("服务设置已更新：%s", ", ".join(changed) or "无变化")
        return json_response({"ok": True, "changed": list(changed), "state": services.settings_store.public_state()})

    @protected
    async def change_password(request: Request) -> Response:
        payload = await read_json(request)
        await run_in_threadpool(
            services.admin.change_password, payload.get("current_password"), payload.get("new_password"),
        )
        return json_response({"ok": True, "message": "口令已更新，其他已登录会话已失效。"})

    @protected
    async def list_tokens(request: Request) -> Response:
        return json_response({"tokens": await run_in_threadpool(services.tokens.list)})

    @protected
    async def create_token(request: Request) -> Response:
        payload = await read_json(request)
        expires_at = None
        days = payload.get("expires_in_days")
        if days not in (None, "", 0):
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days <= 0:
                raise TokenStoreError("有效天数必须是正整数。")
            expires_at = time.time() + float(days) * 86400
        created = await run_in_threadpool(services.tokens.create, str(payload.get("name") or ""), expires_at=expires_at)
        LOG.info("已创建 MCP 访问令牌：%s", created["record"]["name"])
        return json_response(created)

    @protected
    async def revoke_token(request: Request) -> Response:
        record = await run_in_threadpool(services.tokens.revoke, request.path_params["token_id"])
        LOG.info("已撤销 MCP 访问令牌：%s", record["name"])
        return json_response({"ok": True, "record": record})

    @protected
    async def delete_token(request: Request) -> Response:
        await run_in_threadpool(services.tokens.delete, request.path_params["token_id"])
        return json_response({"ok": True})

    # ---- 运维 ----

    @protected
    async def restart(request: Request) -> Response:
        # 优雅退出后由 systemd 或启动器的监督进程重新拉起；留出时间把本次响应发完。
        asyncio.get_running_loop().call_later(1.5, os.kill, os.getpid(), signal.SIGTERM)
        LOG.info("管理页请求重启服务")
        return json_response({
            "ok": True,
            "message": "服务将在约 2 秒后重启（首次加载后端约需 20–60 秒）。若长时间未恢复，请查看服务日志。",
        })

    @protected
    async def logs_tail(request: Request) -> Response:
        try:
            lines = max(1, min(int(request.query_params.get("lines", "200")), 2000))
        except ValueError:
            lines = 200
        log_path = services.logs_dir / LOG_FILENAME
        return json_response({"lines": await _tail_lines(log_path, lines), "path": str(log_path)})

    # ---- 管理页静态文件 ----

    async def index(request: Request) -> Response:
        page = web_dir / "index.html"
        if not page.is_file():
            return Response("管理页尚未构建：请使用包含 web/ 的安装包。\n", status_code=503, media_type="text/plain")
        return FileResponse(page, headers=PAGE_HEADERS)

    async def assets(request: Request) -> Response:
        root = (web_dir / "assets").resolve()
        candidate = (root / request.path_params["path"]).resolve()
        if root not in candidate.parents or not candidate.is_file():
            return Response("Not Found", status_code=404, media_type="text/plain")
        return FileResponse(candidate, headers={"X-Content-Type-Options": "nosniff"})

    return [
        Route("/", index, methods=["GET"]),
        Route("/assets/{path:path}", assets, methods=["GET"]),
        Route("/admin/api/state", state, methods=["GET"]),
        Route("/admin/api/setup", setup, methods=["POST"]),
        Route("/admin/api/login", login, methods=["POST"]),
        Route("/admin/api/logout", logout, methods=["POST"]),
        Route("/admin/api/session", session, methods=["GET"]),
        Route("/admin/api/overview", overview, methods=["GET"]),
        Route("/admin/api/settings", get_settings, methods=["GET"]),
        Route("/admin/api/settings", put_settings, methods=["PUT"]),
        Route("/admin/api/password", change_password, methods=["POST"]),
        Route("/admin/api/tokens", list_tokens, methods=["GET"]),
        Route("/admin/api/tokens", create_token, methods=["POST"]),
        Route("/admin/api/tokens/{token_id}/revoke", revoke_token, methods=["POST"]),
        Route("/admin/api/tokens/{token_id}", delete_token, methods=["DELETE"]),
        Route("/admin/api/service/restart", restart, methods=["POST"]),
        Route("/admin/api/service/logs", logs_tail, methods=["GET"]),
        *create_config_routes(services),
        *create_run_routes(services),
    ]
