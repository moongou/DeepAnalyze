"""协议级端到端自检：用官方 SDK 客户端走真实的远程链路访问 MCP 端点。

    python -m mcp_service.smoke --url http://127.0.0.1:8300/mcp --token <令牌>
    python -m mcp_service.smoke --url ... --token ... --data <数据源ID> --analysis "分析问题"

随安装包一起提供，可在目标主机上直接运行，用于安装后的验收。
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import sys
import time
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

EXPECTED_TOOLS = (
    "ping", "list_data_sources", "list_tables", "describe_table", "query_data", "search_business_knowledge",
    "start_analysis", "get_analysis_status", "get_analysis_result", "get_analysis_artifact", "cancel_analysis",
    "list_analyses",
)


class CheckFailed(RuntimeError):
    """一项检查未通过。"""


def _text(result: Any) -> str:
    return "\n".join(getattr(block, "text", "") for block in result.content or [])


def _data(result: Any, label: str) -> Any:
    if getattr(result, "is_error", False):
        raise CheckFailed(f"{label} 返回错误：{_text(result)[:300]}")
    structured = getattr(result, "structured_content", None)
    return structured if structured is not None else json.loads(_text(result))


@contextlib.asynccontextmanager
async def mcp_client(url: str, token: str, *, read_timeout: float = 120):
    timeout = httpx2.Timeout(connect=15, read=read_timeout, write=60, pool=30)
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=timeout) as http:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            yield client


async def run_checks(url: str, token: str, *, source_id: str = "", question: str = "", sql: str = "",
                     timeout_seconds: int = 1800, output=sys.stdout) -> bool:
    failed = 0

    def report(ok: bool, label: str, detail: str = "") -> None:
        # 每一条“失败”都要计入结果：自检的退出码和返回值是调用方判定验收的依据。
        nonlocal failed
        failed += not ok
        print(f"{'通过' if ok else '失败'}  {label}" + (f"：{detail}" if detail else ""), file=output, flush=True)

    started = time.time()
    try:
        async with mcp_client(url, token) as client:
            tools = await client.list_tools()
            names = [tool.name for tool in tools.tools]
            missing = sorted(set(EXPECTED_TOOLS) - set(names))
            report(not missing, "连接并列出工具", f"共 {len(names)} 个" + (f"，缺少：{', '.join(missing)}" if missing else ""))

            ping = _data(await client.call_tool("ping", {}), "ping")
            report(ping.get("agent_ready") is True, "后端已加载", f"版本 {ping.get('version')}")

            sources = _data(await client.call_tool("list_data_sources", {}), "list_data_sources").get("sources") or []
            report(True, "列出数据源", "、".join(str(item.get("label")) for item in sources) or "（尚未配置）")

            if source_id:
                if source_id not in {str(item.get("id")) for item in sources}:
                    raise CheckFailed(f"数据源 {source_id} 不在已保存的数据源中。")
                tables = _data(await client.call_tool("list_tables", {"source_id": source_id, "limit": 5}), "list_tables")
                report(True, "读取表名", f"可读取 {tables.get('total_available')} 张表")
                first = (tables.get("tables") or [None])[0]
                if first:
                    described = _data(
                        await client.call_tool("describe_table", {"source_id": source_id, "table_name": first, "sample_rows": 1}),
                        "describe_table",
                    )
                    report(bool(described.get("columns")), "读取表结构", f"{first}：{len(described.get('columns') or [])} 个字段")
                if sql:
                    rows = _data(await client.call_tool("query_data", {"source_id": source_id, "sql": sql, "max_rows": 20}), "query_data")
                    report(True, "执行只读查询", f"{len(rows.get('rows') or [])} 行")

            if question:
                run = _data(await client.call_tool("start_analysis", {"question": question}), "start_analysis")
                run_id, session_id = run["run_id"], run["session_id"]
                print(f"      已提交 run_id={run_id} session_id={session_id}，等待完成…", file=output, flush=True)
                deadline = time.time() + timeout_seconds
                status: dict[str, Any] = {}
                while time.time() < deadline:
                    status = _data(
                        await client.call_tool("get_analysis_status", {"run_id": run_id, "wait_seconds": 40}),
                        "get_analysis_status",
                    )
                    tasks = status.get("tasks") or {}
                    print(
                        f"      {int(time.time() - started):>4}s  {status.get('status')}  {status.get('phase')}"
                        + (f"  任务 {tasks.get('completed', 0)}/{tasks.get('total', 0)}" if tasks.get("total") else ""),
                        file=output, flush=True,
                    )
                    if status.get("status") not in ("queued", "running"):
                        break
                report(status.get("status") == "completed", "分析完成", str((status.get("error") or {}).get("message") or ""))
                result = _data(await client.call_tool("get_analysis_result", {"run_id": run_id, "embed_images": True}), "get_analysis_result")
                artifacts = result.get("artifacts") or []
                report(bool(result.get("answer_md") or result.get("report_md")), "取回答复与报告",
                       f"答复 {len(result.get('answer_md') or '')} 字，产物 {len(artifacts)} 个")
                # “完成”只说明流程走到了终点。模型给出的任务计划没有通过应用自己的校验时，
                # 应用会在没有执行任何任务的情况下正常结束；这样的结果不能算分析验收通过。
                done, total = int(tasks.get("completed") or 0), int(tasks.get("total") or 0)
                executed = status.get("status") == "completed" and total > 0 and done > 0 and bool(artifacts)
                detail = f"已验收任务 {done}/{total}，产物 {len(artifacts)} 个"
                if not executed:
                    detail += "；没有已验收的任务与产物，多半是模型给出的任务计划未通过应用校验，可重试或更换分析模型"
                report(executed, "分析实际执行", detail)
                if artifacts:
                    picked = next((item for item in artifacts if item.get("format") in ("md", "pdf")), artifacts[0])
                    blob = _data(await client.call_tool("get_analysis_artifact", {"run_id": run_id, "name": picked["path"]}), "get_analysis_artifact")
                    size = len(base64.b64decode(blob["content_base64"]))
                    report(size == blob.get("bytes"), "取回产物文件", f"{blob.get('name')}（{size} 字节）")
    except CheckFailed as error:
        report(False, str(error))
        return False
    except Exception as error:  # noqa: BLE001 - 自检要把任何异常都变成一条明确的失败项
        report(False, f"自检中断：{error.__class__.__name__}: {str(error)[:300]}")
        return False
    if failed:
        print(f"合计：{failed} 项未通过", file=output, flush=True)
        return False
    report(True, "全部检查结束", f"用时 {int(time.time() - started)} 秒")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mcp_service.smoke", description="MCP 端点端到端自检")
    parser.add_argument("--url", required=True, help="MCP 端点，例如 http://127.0.0.1:8300/mcp")
    parser.add_argument("--token", required=True, help="MCP 访问令牌")
    parser.add_argument("--source", default="", help="可选：用这个数据源检查表名、表结构与查询")
    parser.add_argument("--sql", default="", help="可选：配合 --source 执行的一条只读 SQL")
    parser.add_argument("--analysis", default="", help="可选：提交这个分析问题并等待完成")
    parser.add_argument("--timeout-seconds", type=int, default=1800, help="等待分析完成的最长秒数")
    args = parser.parse_args(argv)
    return 0 if asyncio.run(run_checks(
        args.url, args.token, source_id=args.source, question=args.analysis, sql=args.sql,
        timeout_seconds=args.timeout_seconds,
    )) else 1


if __name__ == "__main__":
    raise SystemExit(main())
