"""把数据目录内的静态访问令牌接入 MCP SDK 自带的 Bearer 校验。"""
from __future__ import annotations

import logging
from typing import Any

import anyio
from mcp.server.auth.provider import AccessToken
from pydantic import Field

from .tokens import TokenStore

LOG = logging.getLogger(__name__)


class McpAccessToken(AccessToken):
    # SDK 允许在子类上附加不对外暴露的字段；这里记下令牌标识，供日志与审计使用。
    token_id: str = Field(default="", repr=False)
    token_name: str = Field(default="", repr=False)


class StaticTokenVerifier:
    """实现 SDK 的 ``TokenVerifier`` 协议：令牌有效时返回访问信息，否则返回 None。"""

    def __init__(self, tokens: TokenStore):
        self.tokens = tokens

    async def verify_token(self, token: str) -> McpAccessToken | None:
        record: dict[str, Any] | None = await anyio.to_thread.run_sync(self.tokens.verify, token)
        if record is None:
            LOG.warning("MCP 请求携带的访问令牌无效、已撤销或已过期")
            return None
        expires_at = record.get("expires_at")
        return McpAccessToken(
            token=token,
            client_id=f"token-{record['id']}",
            scopes=[],
            expires_at=int(expires_at) if expires_at else None,
            token_id=record["id"],
            token_name=record["name"],
        )
