from pathlib import Path
import json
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


def _install_analysis_http_stub(monkeypatch) -> None:
    class _StreamResponse:
        ok = True

        def raise_for_status(self) -> None:
            return None

        def iter_lines(self, decode_unicode=True):
            yield json.dumps({
                "choices": [
                    {
                        "delta": {
                            "content": "<Answer>已完成测试分析结论。</Answer>",
                        }
                    }
                ]
            })

        def close(self) -> None:
            return None

    class _HistoryResponse:
        ok = True

        def json(self):
            return {"runs": []}

    monkeypatch.setattr("case_finding_service.requests.post", lambda *args, **kwargs: _StreamResponse())
    monkeypatch.setattr("case_finding_service.requests.get", lambda *args, **kwargs: _HistoryResponse())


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
    _install_analysis_http_stub(monkeypatch)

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
    assert str(task.get("output_path") or "") == ""
    assert str(task.get("delivery_dir") or "") == ""
    plan_output_path = str((task.get("meta") or {}).get("plan_output_path") or "")
    assert plan_output_path
    assert Path(plan_output_path).is_absolute()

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
    assert str(latest_task.get("delivery_dir") or "").endswith(f"delivery/{task['id']}")
    assert str(latest_task.get("output_path") or "").endswith(".md")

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


def test_case_finding_ingest_force_draft_preserves_plan_and_db_sources(tmp_path) -> None:
    config_dir = tmp_path / "configs"
    workspace_dir = tmp_path / "workspace"

    service = CaseFindingService(str(config_dir), str(workspace_dir))
    username = "tester"

    config = service.get_config(username)
    config["queue"]["auto_enqueue"] = True
    config["queue"]["enabled"] = True
    service.save_config(username, config)

    selected_database_sources = [
        {
            "id": "db-source-1",
            "name": "广东进口企业库",
            "dbType": "postgresql",
            "host": "127.0.0.1",
        }
    ]
    analysis_plan = {
        "option_ids": ["enterprise_scope", "origin_route"],
        "option_titles": ["企业范围核查", "产地与路径核查"],
        "option_prompts": [
            "围绕企业主体与关联收发货人展开核查。",
            "重点核查产地申报与运输路径是否异常。",
        ],
    }
    analysis_prompt = "请先核查广东进口企业与关联收发货人，再比对产地与运输路径。"

    ingest_result = service.ingest(
        username,
        {
            "source_id": "manual-test",
            "force_draft": True,
            "ingest_mode": "batch",
            "selected_database_sources": selected_database_sources,
            "analysis_plan": analysis_plan,
            "analysis_prompt": analysis_prompt,
            "item": {
                "title": "广东进口企业路径核查",
                "summary": "测试线索摘要",
                "case_no": "GD-PLAN-001",
                "enterprise": "广东样例企业",
                "severity": 82,
            },
            "analysis": {
                "analysis_targets": ["价格异常", "产地路径"],
                "risk_signals": ["低报嫌疑", "路径绕行"],
            },
        },
    )

    assert ingest_result["generated_tasks"] >= 1

    task = service.list_tasks(username, limit=10)[0]
    assert task["status"] == "draft"

    meta = task.get("meta") or {}
    assert meta.get("selected_database_sources") == selected_database_sources
    assert meta.get("analysis_plan_ids") == analysis_plan["option_ids"]
    assert meta.get("analysis_plan_titles") == analysis_plan["option_titles"]
    assert meta.get("analysis_plan_prompts") == analysis_plan["option_prompts"]
    assert meta.get("analysis_prompt_draft") == analysis_prompt
    assert meta.get("ingest_mode") == "batch"

    bundle = service._load_task_execution_bundle(username, task["id"])
    prompt = service._build_task_analysis_prompt(username, task["id"], bundle)
    assert "用户确认的分析方案（批量共用方案）" in prompt
    assert "企业范围核查：围绕企业主体与关联收发货人展开核查。" in prompt
    assert analysis_prompt in prompt


def test_case_finding_reingest_existing_item_regenerates_missing_tasks(tmp_path) -> None:
    config_dir = tmp_path / "configs"
    workspace_dir = tmp_path / "workspace"

    service = CaseFindingService(str(config_dir), str(workspace_dir))
    username = "tester"

    item = {
        "title": "广东进口企业低报价格案",
        "summary": "企业在进口商品过程中存在价格异常和证件规避线索。",
        "case_no": "GD-REINGEST-001",
        "enterprise": "广东样例企业",
        "illegal_goods": ["机电设备"],
        "illegal_fact": "当事人以低报价格、未按要求提交监管证件等方式逃避海关监管。",
        "penalty_result": "依法处罚并追缴税款。",
        "severity": 86,
    }
    analysis = {
        "risk_signals": ["价格低报嫌疑", "监管证件缺失"],
        "analysis_targets": ["价格异常", "证件链核查"],
    }

    first_result = service.ingest(
        username,
        {
            "source_id": "remote-test",
            "force_draft": True,
            "item": item,
            "analysis": analysis,
        },
    )

    assert first_result["generated_tasks"] >= 1
    assert "【本案违规/作案手法摘要】" in first_result["analysis_prompt"]
    assert "【本案相关分析角度" in first_result["analysis_prompt"]
    assert "低报价格" in first_result["analysis_prompt"]

    initial_tasks = service.list_tasks(username, limit=20)
    assert initial_tasks
    meta = initial_tasks[0].get("meta") or {}
    assert meta.get("case_fingerprint") == "cn:gd-reingest-001"
    assert any("低报" in line for line in meta.get("case_method_lines") or [])
    assert any("相似行为" in line or "同类手法" in line for line in meta.get("case_specific_angle_lines") or [])

    for task in initial_tasks:
        service.delete_task(username, task["id"])
    assert service.list_tasks(username, limit=20) == []

    second_result = service.ingest(
        username,
        {
            "source_id": "remote-test",
            "force_draft": True,
            "item": item,
            "analysis": analysis,
        },
    )

    assert second_result["status"] == "updated"
    assert second_result["generated_tasks"] >= 1
    assert second_result["existing_tasks"] == 0
    assert service.list_tasks(username, limit=20)


def test_case_finding_preview_connector_generates_unique_remote_ids(tmp_path, monkeypatch) -> None:
    config_dir = tmp_path / "configs"
    workspace_dir = tmp_path / "workspace"

    service = CaseFindingService(str(config_dir), str(workspace_dir))
    username = "tester"

    connector = {
        "id": "test-fetch",
        "name": "测试案件池",
        "type": "fetch",
        "pull_mode": "batch",
        "batch_size": 10,
        "item_path": "items",
    }
    payload = {
        "items": [
            {
                "case_id": "GD-001",
                "title": "广东进口企业核查",
                "summary": "第一条案件",
                "raw_text": "同一案件重复返回",
            },
            {
                "case_id": "GD-001",
                "title": "广东进口企业核查",
                "summary": "第一条案件",
                "raw_text": "同一案件重复返回",
            },
        ]
    }

    monkeypatch.setattr(service, "_prepare_fetch_connector", lambda _username, _connector_id, connector_override=None: connector_override or connector)
    monkeypatch.setattr(service, "_request_remote_connector_payload", lambda _connector: payload)

    preview = service.preview_connector(username, connector["id"])
    ids = [str(item.get("id") or "") for item in preview["items"]]

    assert len(ids) == 2
    assert len(set(ids)) == 2
    assert ids[0].startswith("GD-001-")
    assert ids[1].endswith("-2")
