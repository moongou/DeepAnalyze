"""管理接口：分析运行记录、实时事件与结果下载，以及报告文件路由。

运行管理器的方法是阻塞的，统一放到线程里调用；实时事件用长轮询读取，
经过任何反向代理都不需要额外配置。
"""
from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.routing import Route

from .admin_common import json_response, protected, session_token
from .agent_bridge import AgentError
from .services import Services

LOG = logging.getLogger(__name__)
EVENT_WAIT_SECONDS = 25
FILE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
}


async def call(function, /, *args, **kwargs):
    return await run_in_threadpool(function, *args, **kwargs)


def file_response(path: Path, *, download: bool) -> Response:
    headers = dict(FILE_HEADERS)
    if download:
        # 文件名多为中文：按 RFC 5987 编码，并给只支持 ASCII 的客户端留一个回退名。
        ascii_name = path.name.encode("ascii", "ignore").decode("ascii") or "download"
        headers["Content-Disposition"] = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(path.name)}"
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", headers=headers)


def create_run_routes(services: Services) -> list[Route]:
    def runs():
        if services.runs is None:
            raise AgentError("运行管理未启用：应用后端未加载。")
        return services.runs

    def workspace_file(relative: str) -> Path | None:
        # 路径参数已被服务框架解码过一次；文件名里的 % 再解码会变成别的字符。
        workspace = services.settings.workspace_dir.resolve()
        candidate = (workspace / relative).resolve()
        return candidate if workspace in candidate.parents and candidate.is_file() else None

    async def bounded(request: Request, key: str, default: int, low: int, high: int) -> int:
        try:
            return max(low, min(int(request.query_params.get(key, default)), high))
        except ValueError:
            raise AgentError(f"参数 {key} 必须是整数。") from None

    @protected
    async def list_runs(request: Request) -> Response:
        manager = runs()
        return json_response({
            "runs": await call(manager.list, limit=await bounded(request, "limit", 50, 1, 200),
                               status=request.query_params.get("status") or None),
            "summary": manager.summary(),
        })

    @protected
    async def run_status(request: Request) -> Response:
        return json_response(await call(runs().status, request.path_params["run_id"]))

    @protected
    async def run_events(request: Request) -> Response:
        payload = await call(
            runs().events, request.path_params["run_id"],
            after_seq=await bounded(request, "after", 0, 0, 1 << 62),
            wait_seconds=min(float(request.query_params.get("wait", "0") or 0), EVENT_WAIT_SECONDS),
            limit=await bounded(request, "limit", 2000, 1, 5000),
        )
        return json_response(payload)

    @protected
    async def run_result(request: Request) -> Response:
        return json_response(await call(runs().result, request.path_params["run_id"], embed_images=False))

    @protected
    async def run_artifact(request: Request) -> Response:
        key = str(request.query_params.get("path") or request.path_params.get("name") or "")
        path = await call(runs().artifact_path, request.path_params["run_id"], key)
        return file_response(path, download=request.query_params.get("download") == "1")

    @protected
    async def cancel_run(request: Request) -> Response:
        return json_response(await call(runs().cancel, request.path_params["run_id"]))

    @protected
    async def delete_run(request: Request) -> Response:
        await call(runs().delete, request.path_params["run_id"])
        return json_response({"ok": True})

    async def workspace_files(request: Request) -> Response:
        # 报告里的图片与文件链接：管理页带会话 Cookie，外部工具可带 MCP 令牌。
        authorized = await run_in_threadpool(_authorized, request, services)
        if not authorized:
            return Response("Unauthorized", status_code=401, media_type="text/plain")
        path = workspace_file(request.path_params["path"])
        if path is None:
            return Response("Not Found", status_code=404, media_type="text/plain")
        return file_response(path, download=request.query_params.get("download") == "1")

    return [
        Route("/workspace-files/{path:path}", workspace_files, methods=["GET"]),
        Route("/admin/api/runs", list_runs, methods=["GET"]),
        Route("/admin/api/runs/{run_id}", run_status, methods=["GET"]),
        Route("/admin/api/runs/{run_id}/events", run_events, methods=["GET"]),
        Route("/admin/api/runs/{run_id}/result", run_result, methods=["GET"]),
        Route("/admin/api/runs/{run_id}/artifact", run_artifact, methods=["GET"]),
        Route("/admin/api/runs/{run_id}/cancel", cancel_run, methods=["POST"]),
        Route("/admin/api/runs/{run_id}", delete_run, methods=["DELETE"]),
    ]


def _authorized(request: Request, services: Services) -> bool:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer ") and services.tokens.verify(authorization[7:].strip()):
        return True
    return services.admin.verify_session(session_token(request))
