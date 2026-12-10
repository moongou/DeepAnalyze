"""ASGI 应用：MCP 端点、管理接口、静态管理页和报告文件共用一个端口。

对外只有监听地址和端口这一个变量；页面使用相对路径，接口不生成任何带
端口或主机的绝对地址，因此端口映射、反向代理和路径前缀都不需要改代码。
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator

from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from . import SERVICE_NAME, package_version
from .mcp_auth import StaticTokenVerifier
from .services import Services
from .tools import register_tools

MCP_PATH = "/mcp"
# 令牌校验由 SDK 的 Bearer 中间件完成；issuer_url 仅在启用 OAuth 授权服务器时才会被用到。
_PLACEHOLDER_ISSUER = "http://deepanalyze.mcp.invalid"

INSTRUCTIONS = (
    "DeepAnalyze 数据分析智能体。整体委托类工具把分析问题交给服务端，由它用已配置的"
    "大模型和数据源完成规划、取数、验收与报告：先 start_analysis 获得 run_id，再用 "
    "get_analysis_status 轮询（可传 wait_seconds 长轮询），完成后用 get_analysis_result "
    "取回答复与报告、用 get_analysis_artifact 取回单个文件。只读数据工具用于查看数据源、"
    "表结构和受限查询，不会返回任何密钥。"
)


def build_mcp(services: Services) -> MCPServer:
    mcp = MCPServer(
        name="deepanalyze",
        instructions=INSTRUCTIONS,
        version=package_version(),
        auth=AuthSettings(issuer_url=_PLACEHOLDER_ISSUER, resource_server_url=None, required_scopes=[]),
        token_verifier=StaticTokenVerifier(services.tokens),
    )
    register_tools(mcp, services)
    return mcp


async def healthz(request: Request) -> Response:
    services: Services = request.app.state.services
    return JSONResponse({
        "status": "ok",
        "service": SERVICE_NAME,
        "version": package_version(),
        "uptime_seconds": int(time.time() - services.started_at),
        "agent_ready": services.agent is not None,
    }, headers={"Cache-Control": "no-store"})


def create_app(services: Services, *, surface: str = "all", web_dir=None) -> Starlette:
    """Build the service app.

    ``surface`` selects what one listener exposes: ``all`` (default) serves the MCP
    endpoint and the management page together; ``mcp`` and ``admin`` serve only one
    of them, for deployments that keep the two on separate ports.
    """
    if surface not in ("all", "mcp", "admin"):
        raise ValueError(f"未知的监听形态：{surface}")
    mcp = build_mcp(services) if surface in ("all", "mcp") else None

    routes: list[Route | Mount] = [Route("/healthz", healthz, methods=["GET"])]
    if surface in ("all", "admin"):
        from .admin_api import create_admin_routes

        routes.extend(create_admin_routes(services, web_dir or services.web_dir))
    if mcp is not None:
        mcp_app = mcp.streamable_http_app(
            streamable_http_path=MCP_PATH,
            # 无状态：每个请求自包含，不依赖会话标识，客户端断开或换节点都不影响；
            # JSON 响应：进度靠 get_analysis_status 轮询，不需要服务端推送流。
            # /mcp 必须携带 Bearer 令牌（非浏览器环境凭据），DNS 重绑定拿不到令牌，
            # 因此显式关闭按主机名白名单的校验，内网可经任意 IP、主机名或端口访问。
            stateless_http=True,
            json_response=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        # MCP 应用放在最后兜底：其余路径由它返回 404，不会落到任何其他入口。
        routes.append(Mount("/", app=mcp_app))

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        # SDK 约定：被挂载的 Streamable HTTP 应用的会话管理器由宿主应用的生命周期启动。
        if mcp is not None:
            async with mcp.session_manager.run():
                yield
        else:
            yield
        # 停止时结束所有仍在运行的分析进程，并把中断如实记入运行记录。
        if surface in ("all", "mcp") and services.runs is not None:
            await asyncio.to_thread(services.runs.close)

    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.services = services
    return app
