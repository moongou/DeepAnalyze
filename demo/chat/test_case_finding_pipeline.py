from pathlib import Path
import re
import sys
import time
import types


CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parents[1]

for candidate in (CURRENT_DIR, REPO_ROOT):
    candidate_str = str(candidate)
    if candidate_str not in sys.path:
        sys.path.insert(0, candidate_str)

from agent_utils import _prepare_report_args
from case_finding_service import CaseFindingService


def _install_report_stub(monkeypatch) -> None:
    stub = types.ModuleType("agent_utils")

    def _write_stub(md_text=None, output_path=None, title="分析报告", **_kwargs):
        path = Path(str(output_path))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(md_text or title or ""), encoding="utf-8")
        return True

    stub.generate_report_pdf = _write_stub
    stub.generate_report_docx = _write_stub
    stub.generate_report_pptx = _write_stub
    monkeypatch.setitem(sys.modules, "agent_utils", stub)


def test_prepare_report_args_uses_timestamp_plus_title_filename(tmp_path) -> None:
    _, output_path, _ = _prepare_report_args(
        md_text="# 广东进口企业核查报告\n\n正文",
        output_dir=str(tmp_path),
        title="分析报告",
        default_filename="analysis_report.pdf",
    )

    filename = Path(output_path).name
    assert re.match(r"^\d{12}广东进口企业核查报告\.pdf$", filename), filename


def test_case_finding_queue_executes_and_exports_artifacts(tmp_path, monkeypatch) -> None:
    _install_report_stub(monkeypatch)

    config_dir = tmp_path / "configs"
    workspace_dir = tmp_path / "workspace"
    delivery_dir = tmp_path / "delivery"
    plan_dir = tmp_path / "plans"

    service = CaseFindingService(str(config_dir), str(workspace_dir))
    username = "tester"

    config = service.get_config(username)
    config["queue"]["auto_enqueue"] = False
    config["queue"]["concurrency"] = 1
    config["outputs"]["output_dir"] = str(plan_dir)
    config["outputs"]["delivery_dir"] = str(delivery_dir)
    config["outputs"]["report_formats"] = ["md"]
    config["outputs"]["save_mode"] = "report_and_project"
    config["outputs"]["package_mode"] = "separate"
    config["outputs"]["cleanup_mode"] = "runtime_only"
    service.save_config(username, config)

    ingest_result = service.ingest(
        username,
        {
            "source_id": "manual-test",
            "item": {
                "title": "广东进口企业核查",
                "summary": "测试线索摘要",
                "case_no": "GD-001",
                "enterprise": "广东样例企业",
                "severity": 88,
                "source_url": "https://example.test/case/GD-001",
            },
            "analysis": {
                "analysis_focus": "核查企业进口价格与关联主体",
                "analysis_targets": ["价格异常"],
                "risk_signals": ["价格低报嫌疑"],
            },
        },
    )

    assert ingest_result["generated_tasks"] >= 1

    task = service.list_tasks(username, limit=10)[0]
    assert Path(str(task["output_path"])) .is_absolute()

    service.enqueue_task(username, task["id"])

    deadline = time.time() + 15
    latest_task = {}
    while time.time() < deadline:
        latest_task = next((item for item in service.list_tasks(username, limit=10) if item["id"] == task["id"]), {})
        if latest_task.get("status") in {"completed", "failed"}:
            break
        time.sleep(0.2)

    assert latest_task.get("status") == "completed", latest_task
    assert latest_task.get("completed_flag") is True

    artifacts = latest_task.get("artifacts") or []
    assert artifacts, latest_task

    report_artifact = next(item for item in artifacts if str(item.get("format") or "").lower() == "md")
    report_path = Path(str(report_artifact["path"]))
    assert report_path.exists()
    assert re.match(r"^\d{12}.+\.md$", report_path.name), report_path.name

    project_artifact = next(item for item in artifacts if str(item.get("kind") or "") == "project")
    project_path = Path(str(project_artifact["path"]))
    assert project_path.is_dir()
    assert (project_path / "manifest.json").exists()
    assert (project_path / "report.md").exists()

    runtime_dir = workspace_dir / username / "case_finding" / "runs" / str(task["id"])
    assert not runtime_dir.exists()
