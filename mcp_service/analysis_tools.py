"""整体委托类工具：把分析问题交给服务端，由它用已配置的模型和数据源完成规划、取数、验收与报告。"""
from __future__ import annotations

import functools
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from .admin_common import BackendUnavailable
from .agent_bridge import AgentError
from .run_manager import ACTIVE_STATUSES, ANSWER_PREVIEW_LIMIT, SESSION_ID_PATTERN, RunError, RunManager
from .services import Services

MAX_QUESTION_CHARS = 20000
MAX_HISTORY_MESSAGES = 40
MAX_HISTORY_CHARS = 400000

ReportFormat = Literal["md", "pdf", "docx", "pptx", "xlsx"]
Strategy = Literal["聚焦诉求", "适度扩展", "广泛延展"]
Language = Literal["zh-CN", "en"]


class HistoryMessage(BaseModel):
    """此前对话中的一条消息；只保留用户与助手可见的文本。"""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=100_000)


def guarded(function):
    """Turn expected service errors into tool errors with the same message."""
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except (RunError, AgentError, BackendUnavailable) as error:
            raise ToolError(str(error)) from error
    return wrapped


def register(mcp: MCPServer, services: Services) -> None:
    def manager() -> RunManager:
        if services.agent is None or services.runs is None:
            raise BackendUnavailable("应用后端未加载：当前以诊断模式运行，无法执行分析。")
        return services.runs

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=False, idempotentHint=False, openWorldHint=True))
    @guarded
    def start_analysis(
        question: str,
        session_id: str | None = None,
        history: list[HistoryMessage] | None = None,
        data_source_ids: list[str] | None = None,
        report_types: list[ReportFormat] | None = None,
        strategy: Strategy = "聚焦诉求",
        analysis_language: Language = "zh-CN",
    ) -> dict[str, Any]:
        """提交一个数据分析问题并立即返回 run_id，分析在服务端后台进行。

        服务端会用已配置的大模型和数据源完成规划、SQL 取数、验收和报告，结果与
        网页版一致。提交后用 get_analysis_status 轮询（可传 wait_seconds 长轮询），
        结束后用 get_analysis_result 取回答复与报告、用 get_analysis_artifact 取回文件。

        Args:
            question: 本次要分析的问题，用自然语言完整描述目标、范围与口径要求。
            session_id: 续聊时传入此前返回的 session_id；省略则开始新会话。
            history: 此前对话中的用户与助手消息（不含本次问题），仅续聊时需要。
            data_source_ids: 要使用的数据源 ID；省略表示使用全部已保存的数据源。
            report_types: 需要的报告文件格式；省略为 ["md", "pdf"]。
            strategy: 分析展开范围，默认“聚焦诉求”。
            analysis_language: 报告语言，zh-CN 或 en。
        """
        text = str(question or "").strip()
        if not 1 <= len(text) <= MAX_QUESTION_CHARS:
            raise ToolError(f"问题长度须在 1–{MAX_QUESTION_CHARS} 个字符之间。")
        messages = history or []
        if len(messages) > MAX_HISTORY_MESSAGES or sum(len(item.content) for item in messages) > MAX_HISTORY_CHARS:
            raise ToolError(f"对话历史过长：最多 {MAX_HISTORY_MESSAGES} 条、合计 {MAX_HISTORY_CHARS} 个字符。")
        runs = manager()
        if session_id is not None:
            session_id = str(session_id).strip()
            if not SESSION_ID_PATTERN.fullmatch(session_id):
                raise ToolError("session_id 格式无效。")
            if not runs.session_exists(session_id):
                raise ToolError("session_id 不存在；续聊时请传入此前 start_analysis 返回的 session_id。")
        sources = services.agent.data_sources(mask=False)
        known = {str(item.get("id") or "") for item in sources}
        selected = [str(item) for item in (data_source_ids or [])]
        unknown = sorted(set(selected) - known)
        if unknown:
            raise ToolError(f"未知的数据源 ID：{', '.join(unknown)}。可用 list_data_sources 查看。")
        formats = list(dict.fromkeys(str(item).lower() for item in (report_types or ["md", "pdf"])))
        return runs.create(
            question=text, history=[item.model_dump() for item in messages], session_id=session_id,
            data_source_ids=selected or None, report_types=formats, strategy=strategy, language=analysis_language,
        )

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def get_analysis_status(run_id: str, wait_seconds: int = 0, output_tail_chars: int = 2000) -> dict[str, Any]:
        """查询一次分析的进度。status 为 completed、failed 或 cancelled 时结束。

        Args:
            run_id: start_analysis 返回的运行标识。
            wait_seconds: 最长等待秒数（0–50）。分析未结束时会阻塞到结束或超时，再返回最新进度。
            output_tail_chars: 返回最近输出的字符数（200–8000），便于查看进展。
        """
        return manager().status(run_id, wait_seconds=wait_seconds, tail_chars=output_tail_chars)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def get_analysis_result(run_id: str, embed_images: bool = True, max_chars: int = ANSWER_PREVIEW_LIMIT) -> dict[str, Any]:
        """取回已结束分析的最终答复、报告 Markdown 与产物清单。

        Args:
            run_id: start_analysis 返回的运行标识。
            embed_images: 为 true 时把报告中的图片内嵌为 data URI，使文本自包含。
            max_chars: 答复与报告各自返回的最大字符数（1000–200000），超出会截断并标记 truncated。
        """
        return manager().result(run_id, embed_images=bool(embed_images), max_chars=max_chars)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def get_analysis_artifact(run_id: str, name: str) -> dict[str, Any]:
        """取回一次分析产出的单个文件（报告、图表或数据文件），内容以 base64 返回。

        Args:
            run_id: start_analysis 返回的运行标识。
            name: 产物清单中的 path；文件名在清单中唯一时也可以直接用文件名。
        """
        return manager().artifact(run_id, str(name or "").strip())

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True, idempotentHint=True, readOnlyHint=False))
    @guarded
    def cancel_analysis(run_id: str) -> dict[str, Any]:
        """停止一次尚未结束的分析；已完成的任务账本保留，可在同一会话重新提交。"""
        return manager().cancel(run_id)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @guarded
    def list_analyses(limit: int = 20, status: str | None = None) -> dict[str, Any]:
        """列出本服务上的分析运行记录，最新的在前。

        Args:
            limit: 返回条数（1–200）。
            status: 可选，按状态过滤：queued、running、completed、failed、cancelled。
        """
        wanted = str(status or "").strip() if status is not None else ""
        if wanted and wanted not in {*ACTIVE_STATUSES, "completed", "failed", "cancelled"}:
            raise ToolError("status 只能是 queued、running、completed、failed 或 cancelled。")
        runs = manager().list(limit=max(1, min(int(limit or 20), 200)), status=wanted or None)
        return {"runs": runs, "summary": manager().summary()}
