"""运行管理器单元测试（使用确定性假分析子进程 fake_worker）。"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcp_service.run_manager import RunError, RunManager
from mcp_service.services import Services


class FakeAgent:
    def analysis_provider(self):
        return {"model": "fake", "baseUrl": "http://127.0.0.1"}


class RunManagerTests(unittest.TestCase):
    def _make_manager(self, tmp: str) -> tuple[Services, RunManager]:
        release = Path(tmp) / "release"
        app_dir = release / "demo" / "chat"
        app_dir.mkdir(parents=True)
        (release / "mcp_service").symlink_to(Path(__file__).resolve().parents[1])
        data_dir = Path(tmp) / "data"
        env = {
            "DEEPANALYZE_MCP_DATA_DIR": str(data_dir),
            "DEEPANALYZE_MCP_MAX_CONCURRENT_RUNS": "2",
        }
        services = Services.create(data_dir=str(data_dir), app_dir=str(app_dir), environ=env)
        services.agent = FakeAgent()
        services.backend_environ = dict(os.environ, DEEPANALYZE_MCP_DATA_DIR=str(data_dir))
        with mock.patch.dict(os.environ, {"DEEPANALYZE_MCP_WORKER_MODULE": "mcp_service.tests.fake_worker"}):
            manager = RunManager(services)
        services.runs = manager
        return services, manager

    def _create(self, manager: RunManager, question: str) -> dict:
        return manager.create(
            question=question,
            history=[],
            session_id=None,
            data_source_ids=None,
            report_types=["markdown"],
            strategy="聚焦诉求",
            language="zh-CN",
        )

    def test_complete_artifacts_and_embedded_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            _services, manager = self._make_manager(tmp)
            try:
                created = self._create(manager, "请生成测试分析报告")
                run_id = created["run_id"]
                st = manager.status(run_id, wait_seconds=20)
                self.assertEqual(st["status"], "completed")

                result = manager.result(run_id, embed_images=True)
                self.assertEqual(result["status"], "completed")
                self.assertIn("模拟结论", result["answer_md"] or "")
                self.assertIn("data:image/png;base64,", result["report_md"] or "")
                names = [a["name"] for a in result["artifacts"]]
                self.assertIn("测试报告.md", names)
                self.assertIn("chart.png", names)
                # 应用为调用技能生成的无后缀辅助脚本不是交付物（旧记录里已收进的，读取时也略过）。
                self.assertNotIn("markdown2pdf", names)
                manager._get(run_id).record["artifacts"].append(
                    {"name": "markdown2pdf", "format": "", "bytes": 1, "sha256": "0" * 64, "path": "x/markdown2pdf"},
                )
                self.assertNotIn(
                    "markdown2pdf", [a["name"] for a in manager.result(run_id, embed_images=False)["artifacts"]],
                )

                art = manager.artifact(run_id, "chart.png")
                self.assertEqual(art["mime"], "image/png")
                self.assertTrue(art["content_base64"])
            finally:
                manager.close()

    def test_fail_crash_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            _services, manager = self._make_manager(tmp)
            try:
                r_fail = self._create(manager, "fail")["run_id"]
                st_fail = manager.status(r_fail, wait_seconds=15)
                self.assertEqual(st_fail["status"], "failed")
                self.assertIn("模拟的分析失败", st_fail["error"]["message"])

                r_crash = self._create(manager, "crash")["run_id"]
                st_crash = manager.status(r_crash, wait_seconds=15)
                self.assertEqual(st_crash["status"], "failed")

                r_slow = self._create(manager, "slow")["run_id"]
                manager.status(r_slow, wait_seconds=1)
                cancelled = manager.cancel(r_slow)
                self.assertIn(cancelled["status"], ("cancelling", "cancelled"))
                st_cancel = manager.status(r_slow, wait_seconds=15)
                self.assertEqual(st_cancel["status"], "cancelled")

                with self.assertRaises(RunError):
                    manager.status("r-does-not-exist")
            finally:
                manager.close()

    def test_events_are_complete_and_not_repeated_when_paged(self):
        with tempfile.TemporaryDirectory() as tmp:
            _services, manager = self._make_manager(tmp)
            try:
                run_id = self._create(manager, "chatty")["run_id"]
                status = manager.status(run_id, wait_seconds=30)
                self.assertEqual(status["status"], "completed")
                self.assertGreater(status["events"], 300)

                # 每页只允许 3 条，按返回的游标读到底：内容既不重复也不缺失。
                texts, types, cursor, pages = [], [], 0, 0
                while True:
                    page = manager.events(run_id, after_seq=cursor, limit=3)
                    pages += 1
                    self.assertLess(pages, 50, "游标没有前进，读取陷入循环")
                    types.extend(event["type"] for event in page["events"])
                    texts.extend(event["text"] for event in page["events"] if event["type"] == "delta")
                    self.assertEqual(page["events"][-1]["seq"], page["seq"])
                    cursor = page["seq"]
                    if cursor >= page["latest"]:
                        break
                self.assertEqual(types[0], "start")
                self.assertEqual(types[-1], "done")
                joined = "".join(texts)
                self.assertIn("".join(f"片段{index}；" for index in range(300)), joined)
                self.assertEqual(joined.count("<Analyze>理解问题</Analyze>"), 1)
                self.assertIn("模拟结论", joined)

                # 默认一次读取：连续的增量被合并，条数远小于原始事件数，游标即最新事件。
                whole = manager.events(run_id)
                self.assertEqual(whole["seq"], whole["latest"])
                self.assertLess(len(whole["events"]), 20)
                self.assertEqual("".join(e["text"] for e in whole["events"] if e["type"] == "delta"), joined)
            finally:
                manager.close()

    def test_stalled_acceptance_is_reported_in_the_status_hint(self):
        from datetime import datetime, timezone

        from mcp_service.run_manager import STALL_EXECUTIONS, _stall_hint, _stall_metrics

        now = 1_900_000_000

        def at(seconds_ago: float) -> str:
            return datetime.fromtimestamp(now - seconds_ago, timezone.utc).isoformat()

        # 模型每轮都重做 T5 并执行成功，但验收始终不通过：任务状态只是在“进行中/待验收”之间来回。
        events = [
            {"kind": "task_started", "at": at(900)},
            {"kind": "execution_recorded", "at": at(890)},
            {"kind": "task_completed", "at": at(600)},
            *[{"kind": "execution_recorded", "at": at(590 - 60 * index)} for index in range(STALL_EXECUTIONS + 1)],
        ]
        metrics = _stall_metrics({"events": events}, now=now)
        self.assertEqual(metrics["executions_since_progress"], STALL_EXECUTIONS + 1)
        self.assertEqual(metrics["seconds_since_progress"], 600)

        tasks = {**metrics, "awaiting_review": 1, "blocked": 2, "all_completed": False}
        hint = _stall_hint(tasks)
        self.assertIn(f"已连续执行 {STALL_EXECUTIONS + 1} 次", hint)
        self.assertIn("待验收 1 项、受阻 2 项", hint)
        self.assertIn("cancel_analysis", hint)

        # 未达到阈值、全部完成或没有事件时不提示。
        self.assertEqual(_stall_hint({**tasks, "executions_since_progress": STALL_EXECUTIONS - 1}), "")
        self.assertEqual(_stall_hint({**tasks, "all_completed": True}), "")
        self.assertEqual(_stall_metrics({"events": []}, now=now), {"executions_since_progress": 0, "seconds_since_progress": 0})
        # 有任务被判定受阻也算一次了结，重新开始计数。
        resolved = _stall_metrics({"events": [*events, {"kind": "task_blocked", "at": at(30)}]}, now=now)
        self.assertEqual(resolved, {"executions_since_progress": 0, "seconds_since_progress": 30})

    def test_finished_run_without_any_registered_task_says_so(self):
        from mcp_service.run_manager import _completion_hint

        self.assertIn("分析完成", _completion_hint({"tracking": "tracked", "total": 4, "completed": 4}))
        # 模型两次给出的任务计划都没通过应用校验：流程正常结束，但没有登记任何任务，也没有执行分析。
        for tasks in (None, {"tracking": "legacy_untracked", "total": 0, "completed": 0}):
            hint = _completion_hint(tasks)
            self.assertIn("没有登记任何任务", hint)
            self.assertIn("没有通过应用自己的校验", hint)
            self.assertNotIn("分析完成", hint)

    def test_report_images_written_as_other_paths_still_display(self):
        import re

        with tempfile.TemporaryDirectory() as tmp:
            services, manager = self._make_manager(tmp)
            try:
                run_id = self._create(manager, "relative 请生成测试分析报告")["run_id"]
                status = manager.status(run_id, wait_seconds=20)
                self.assertEqual(status["status"], "completed")
                base = f"/workspace-files/{services.settings.owner}/{status['session_id']}/generated"
                plain = manager.result(run_id, embed_images=False)

                # 相对会话目录、相对报告目录、本机绝对路径、带标题：指向同一个文件，改写后地址完全一致。
                self.assertEqual(plain["report_md"].count(f"]({base}/chart.png"), 4)
                self.assertEqual(plain["report_md"].count(f"]({base}/%E8%B6%8B%E5%8A%BF%20%E5%9B%BE.png)"), 2)
                self.assertIn(f']({base}/chart.png "标题")', plain["report_md"])
                self.assertNotIn(str(services.settings.workspace_dir), plain["report_md"])
                self.assertIn("![代码块示例](chart.png)", plain["report_md"])
                self.assertIn(f"]({base}/chart.png)", plain["answer_md"])

                # 经 MCP 取结果时图片内嵌，不再留下取不到的相对地址。
                embedded = manager.result(run_id)
                targets = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", embedded["report_md"])
                # 代码块里的那一行是示例，保持原样；其余六张全部内嵌。
                self.assertEqual(targets.count("chart.png"), 1)
                self.assertEqual(sum(target.startswith("data:image/png;base64,") for target in targets), 6)
                self.assertIn("data:image/png;base64,", embedded["answer_md"])
                self.assertNotIn("](generated/", embedded["answer_md"])

                # 文件名里的“%20”不能被当成地址编码再解码一次。
                import base64
                percent = next(a for a in plain["artifacts"] if a["name"] == "增长50%2024.csv")
                self.assertTrue(percent["path"].endswith("/generated/增长50%2024.csv"))
                for key in (percent["name"], percent["path"]):
                    self.assertEqual(base64.b64decode(manager.artifact(run_id, key)["content_base64"]), "口径,数值\n".encode())
            finally:
                manager.close()

    def test_formal_report_is_not_the_first_markdown_by_name(self):
        # 分析常把结果表另存成 .md，文件名按字母序排在报告前面；正式报告沿用应用的规则：最新 PDF 的同名 Markdown。
        for keyword, expected in (("twomd", "分析报告.md"), ("twomd nopdf", "结果报告.md"), ("twomd plain", "notes.md")):
            with self.subTest(keyword=keyword), tempfile.TemporaryDirectory() as tmp:
                _services, manager = self._make_manager(tmp)
                try:
                    run_id = self._create(manager, f"{keyword} 请生成测试分析报告")["run_id"]
                    self.assertEqual(manager.status(run_id, wait_seconds=20)["status"], "completed")
                    result = manager.result(run_id, embed_images=False)
                    self.assertEqual(result["report_name"], expected)
                    self.assertGreater(len([a for a in result["artifacts"] if a["format"] == "md"]), 1)
                finally:
                    manager.close()

    def test_session_links_are_resolved_only_to_existing_files_of_this_session(self):
        from mcp_service.run_manager import resolve_session_links

        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            session = workspace / "mcp" / "session_1"
            generated = session / "generated"
            other = workspace / "mcp" / "session_2" / "generated"
            generated.mkdir(parents=True)
            other.mkdir(parents=True)
            for name in ("chart.png", "我的 图表.png", "data.csv"):
                (generated / name).write_bytes(b"x")
            (other / "secret.png").write_bytes(b"x")
            base = "/workspace-files/mcp/session_1/generated"
            text = "\n".join([
                "![相对会话目录](generated/chart.png)",
                "![相对报告目录](./chart.png)",
                f"![本机绝对路径]({generated / 'chart.png'})",
                "![旧版本地址](http://localhost:8100/workspace-files/mcp/session_1/generated/chart.png)",
                "![已规范](/workspace-files/mcp/session_1/generated/chart.png)",
                "![编码过](chart%2Epng)",
                "![带标题](chart.png \"说明\")",
                "![含空格](<我的 图表.png>)",
                "![未加尖括号](我的 图表.png)",
                "[数据](data.csv)",
                "[图][ref]",
                "",
                "[ref]: data.csv",
                "![不存在](missing.png)",
                "![其它会话](../session_2/generated/secret.png)",
                f"![其它会话绝对路径]({other / 'secret.png'})",
                "![外部](https://example.invalid/chart.png)",
                "[锚点](#结论)",
                "`![行内代码](chart.png)`",
                "~~~",
                "![代码块示例](chart.png)",
                "~~~",
            ])
            resolved = resolve_session_links(text, workspace, session, [generated, session])

            self.assertEqual(resolved.count(f"]({base}/chart.png"), 7)
            self.assertEqual(resolved.count(f"]({base}/%E6%88%91%E7%9A%84%20%E5%9B%BE%E8%A1%A8.png)"), 2)
            self.assertEqual(resolved.count(f"{base}/data.csv"), 2)
            self.assertIn(f']({base}/chart.png "说明")', resolved)
            for unchanged in (
                "![不存在](missing.png)",
                "![其它会话](../session_2/generated/secret.png)",
                f"]({other / 'secret.png'})",
                "![外部](https://example.invalid/chart.png)",
                "[锚点](#结论)",
                "`![行内代码](chart.png)`",
                "![代码块示例](chart.png)",
            ):
                self.assertIn(unchanged, resolved)
            self.assertEqual(resolve_session_links(None, workspace, session, [generated]), None)


if __name__ == "__main__":
    unittest.main()
