"""MCP 工具注册入口：各工具模块在此汇总。"""
from __future__ import annotations

import time
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import SERVICE_NAME, package_version
from .services import Services


def register_tools(mcp: MCPServer, services: Services) -> None:
    """整体委托类工具见 analysis_tools，只读数据工具见 data_tools。"""
    from . import analysis_tools, data_tools

    analysis_tools.register(mcp, services)
    data_tools.register(mcp, services)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def ping() -> dict[str, Any]:
        """探活：返回 MCP 服务版本与运行状态。不访问数据库或模型，可用于确认连接与令牌有效。"""
        return {
            "service": SERVICE_NAME,
            "version": package_version(),
            "uptime_seconds": int(time.time() - services.started_at),
            "agent_ready": services.agent is not None,
        }
