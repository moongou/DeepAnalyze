"""只读数据工具：查看已保存的数据源、表结构、受限查询结果与离线业务知识。不返回任何密钥。"""
from __future__ import annotations

import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .agent_bridge import AgentError, is_secret_key, json_safe
from .analysis_tools import guarded
from .services import Services

def _env_int(name: str, default: int) -> int:
    raw = str(os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


# 取数行数与结果字符数：默认 1000 行、上限 2 万行、200 万字符，可用环境变量调整。
DEFAULT_QUERY_ROWS = _env_int("DEEPANALYZE_MCP_QUERY_ROWS", 1000)
MAX_QUERY_ROWS = _env_int("DEEPANALYZE_MCP_QUERY_MAX_ROWS", 20_000)
MAX_CELL_CHARS = 2000
MAX_RESULT_CHARS = _env_int("DEEPANALYZE_MCP_RESULT_CHARS", 2_000_000)
KNOWLEDGE_SEARCH_LIMIT = 200
DEFAULT_TABLE_PAGE = 200
MAX_TABLE_PAGE = 500
SOURCE_SUMMARY_KEYS = ("host", "port", "database", "schema", "region")
MAXCOMPUTE_TYPES = {"maxcompute", "odps", "mc", "aliyun_odps"}
MAXCOMPUTE_SUMMARY_KEYS = ("endpoint", "project", "schema", "tunnel_endpoint")


def source_of(services: Services, source_id: str) -> dict:
    if services.agent is None:
        raise AgentError("应用后端未加载，无法访问数据源。")
    return services.agent.find_source(services.agent.data_sources(mask=False), str(source_id or "").strip())


def source_summary(connection: dict) -> dict[str, Any]:
    """Where a saved source points, in the terms of its database type; never its credentials.

    Parameters are stored under the application's field names (an endpoint in ``host``, a project in
    ``database``), so MaxCompute is described in its own words for a model that writes ODPS SQL.
    """
    config = connection.get("config") or {}
    db_type = str(connection.get("dbType") or connection.get("db_type") or "").strip().lower()
    keys = SOURCE_SUMMARY_KEYS
    if db_type in MAXCOMPUTE_TYPES:
        config = {**config, "endpoint": config.get("endpoint") or config.get("host"),
                  "project": config.get("project") or config.get("database")}
        config.pop("host", None)
        config.pop("database", None)
        keys = MAXCOMPUTE_SUMMARY_KEYS
    return {
        "id": connection.get("id"), "label": connection.get("label") or connection.get("id"),
        "db_type": connection.get("dbType") or connection.get("db_type"),
        **{key: config.get(key) for key in keys if config.get(key) not in (None, "") and not is_secret_key(key)},
    }


def bound_rows(rows: list[dict]) -> tuple[list[dict], bool]:
    """Clamp cells and total size so one result stays within what a model can consume."""
    budget, bounded, truncated = MAX_RESULT_CHARS, [], False
    for row in rows:
        clamped = {}
        for key, value in row.items():
            text = value if isinstance(value, str) else json_safe(value)
            if isinstance(text, str) and len(text) > MAX_CELL_CHARS:
                text, truncated = f"{text[:MAX_CELL_CHARS]}…（已截断）", True
            clamped[key] = text
        size = sum(len(str(value)) for value in clamped.values()) + len(clamped) * 4
        if bounded and budget - size < 0:
            truncated = True
            break
        budget -= size
        bounded.append(clamped)
    return bounded, truncated


def register(mcp: MCPServer, services: Services) -> None:
    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def list_data_sources() -> dict[str, Any]:
        """列出服务端已保存、可供分析使用的数据源（标识、名称、类型与连接目标）。不包含任何密钥。"""
        if services.agent is None:
            raise AgentError("应用后端未加载，无法访问数据源。")
        return {"sources": [source_summary(item) for item in services.agent.data_sources(mask=False)]}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def list_tables(source_id: str, keyword: str = "", offset: int = 0, limit: int = DEFAULT_TABLE_PAGE) -> dict[str, Any]:
        """分页列出某个数据源中可读取的表名。

        Args:
            source_id: 数据源 ID，来自 list_data_sources。
            keyword: 可选，按表名包含的关键字过滤。
            offset: 分页偏移，从 0 开始。
            limit: 每页条数（1–500）。
        """
        if services.agent is None:
            raise AgentError("应用后端未加载，无法访问数据源。")
        source = source_of(services, source_id)
        page = services.agent.list_tables(
            str(source.get("dbType") or source.get("db_type") or ""), source.get("config") or {},
            query=str(keyword or "")[:200], offset=max(int(offset or 0), 0),
            limit=max(1, min(int(limit or DEFAULT_TABLE_PAGE), MAX_TABLE_PAGE)),
        )
        if not page.get("success"):
            raise AgentError(str(page.get("message") or "读取表名失败。"))
        return {
            "source_id": source.get("id"), "tables": [item.get("name") for item in page.get("tables") or []],
            "total_available": page.get("total_available"), "total_matched": page.get("total_matched"),
            "offset": page.get("offset"), "limit": page.get("limit"), "has_more": page.get("has_more"),
        }

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def describe_table(source_id: str, table_name: str, sample_rows: int = 0) -> dict[str, Any]:
        """查看一张表的字段、类型、注释和分区，可选择附带少量样例行。

        Args:
            source_id: 数据源 ID，来自 list_data_sources。
            table_name: 物理表名，来自 list_tables。
            sample_rows: 附带的样例行数（0–10），默认 0。样例只用于了解数据形态，不应当作统计依据。
        """
        name = str(table_name or "").strip()
        if not name:
            raise ToolError("请指定表名。")
        described = services.agent.describe_table(source_of(services, source_id), name, sample_rows=max(0, min(int(sample_rows or 0), 10)))
        return json_safe(described)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def query_data(source_id: str, sql: str, max_rows: int = DEFAULT_QUERY_ROWS) -> dict[str, Any]:
        """在数据源上执行一条只读 SQL 并返回有限的行，用于核对口径或取少量明细。

        只接受单条 SELECT / WITH 查询；服务端按 max_rows 截断读取，不代表全量结果。
        大批量取数请改用 start_analysis，由分析在服务端完成并落为数据文件。

        Args:
            source_id: 数据源 ID，来自 list_data_sources。
            sql: 单条只读 SQL。MaxCompute 数据源请使用其 SQL 方言。
            max_rows: 最多返回的行数（默认 1000，上限可由服务端配置，默认 2 万）。字段全部返回；
                单元格超过长度会截断，整体超过字符预算时停止返回并标记 truncated。
        """
        statement = str(sql or "").strip()
        if not statement:
            raise ToolError("SQL 不能为空。")
        result = services.agent.query(
            source_of(services, source_id), statement, max_rows=max(1, min(int(max_rows or DEFAULT_QUERY_ROWS), MAX_QUERY_ROWS)),
        )
        rows, clipped = bound_rows(result["rows"])
        return {
            "columns": result["columns"], "rows": rows, "row_count": len(rows),
            "truncated": bool(result.get("truncated") or clipped),
            "message": result.get("message"),
        }

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def search_business_knowledge(query: str, limit: int = 20) -> dict[str, Any]:
        """检索服务端的离线业务知识库与表业务描述：业务表名、字段含义、代码解释与业务口径。

        分析时服务端会自动检索并注入相关的表描述；这个工具用于事先核对口径，或在自行编写 SQL 时查
        字段的业务含义。返回的 ``hits`` 是知识库条目，``table_descriptions`` 是用户资料整理出的整表描述
        （粒度、口径、注意事项、字段释义；``status`` 为 confirmed 表示人工确认过，draft 表示尚未确认）。

        Args:
            query: 检索词，可以是表名、字段名或业务术语。
            limit: 最多返回条数（1–200），默认 20。
        """
        text = str(query or "").strip()
        if not text:
            raise ToolError("检索词不能为空。")
        if services.agent is None:
            raise AgentError("应用后端未加载，无法访问业务知识。")
        result: dict[str, Any] = {
            "hits": services.agent.knowledge_search(text, max(1, min(int(limit or 20), KNOWLEDGE_SEARCH_LIMIT))),
        }
        # 表描述只是附加信息：读不到时照常返回知识库条目，并把原因带回去。
        try:
            result["table_descriptions"] = services.agent.description_search(
                text, max(1, min(int(limit or 20), KNOWLEDGE_SEARCH_LIMIT)),
            )
        except Exception as failure:  # 表描述读不到不影响知识库条目
            result["table_descriptions"] = []
            result["table_descriptions_error"] = (str(failure).strip() or failure.__class__.__name__)[:300]
        return result
