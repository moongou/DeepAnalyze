"""自检脚本的判定：流程走到终点，但没有任何已验收任务与产物时，不能算分析通过。"""
from __future__ import annotations

import asyncio
import base64
import io
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace

import mcp_service.smoke as smoke

ARTIFACT = {"format": "md", "path": "generated/report.md", "name": "report.md", "bytes": 5}


class FakeClient:
    """按工具名返回预设结果的 MCP 客户端。"""

    def __init__(self, status: dict, artifacts: list[dict]):
        self.status, self.artifacts = status, artifacts

    async def list_tools(self):
        return SimpleNamespace(tools=[SimpleNamespace(name=name) for name in smoke.EXPECTED_TOOLS])

    async def call_tool(self, name, arguments):
        replies = {
            "ping": {"agent_ready": True, "version": "test"},
            "list_data_sources": {"sources": []},
            "start_analysis": {"run_id": "r-1", "session_id": "s-1"},
            "get_analysis_status": self.status,
            "get_analysis_result": {"answer_md": "答复", "artifacts": self.artifacts},
            "get_analysis_artifact": {
                "content_base64": base64.b64encode(b"abcde").decode(), "bytes": 5, "name": "report.md",
            },
        }
        return SimpleNamespace(structured_content=replies[name], is_error=False, content=[])


class SmokeChecksTests(unittest.TestCase):
    def run_checks(self, status: dict, artifacts: list[dict]) -> tuple[bool, str]:
        client = FakeClient(status, artifacts)

        @asynccontextmanager
        async def fake_client(url, token, **_):
            yield client

        original, smoke.mcp_client = smoke.mcp_client, fake_client
        try:
            output = io.StringIO()
            passed = asyncio.run(smoke.run_checks(
                "http://unused/mcp", "dam_test", question="统计近三年数量", output=output,
            ))
        finally:
            smoke.mcp_client = original
        return passed, output.getvalue()

    def test_real_analysis_is_accepted_when_tasks_and_artifacts_exist(self):
        passed, output = self.run_checks({"status": "completed", "tasks": {"total": 3, "completed": 3}}, [ARTIFACT])
        self.assertTrue(passed)
        self.assertIn("通过  分析完成", output)
        self.assertIn("通过  分析实际执行：已验收任务 3/3，产物 1 个", output)

    def test_finished_without_any_registered_task_is_not_a_pass(self):
        # 模型两次给出的任务计划都没通过应用校验：流程正常结束，答复里只有系统的“部分完成”说明。
        passed, output = self.run_checks({"status": "completed", "tasks": None}, [])
        self.assertFalse(passed)
        self.assertIn("通过  分析完成", output)
        self.assertIn("失败  分析实际执行：已验收任务 0/0，产物 0 个；没有已验收的任务与产物", output)
        self.assertIn("任务计划未通过应用校验", output)


if __name__ == "__main__":
    unittest.main()
