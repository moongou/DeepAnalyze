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
from case_finding_service import DEFAULT_PROMPT_SKELETONS, CaseFindingService, _normalize_prompt_skeletons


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


def test_prompt_skeleton_normalization_keeps_defaults_sorted_and_locked() -> None:
    normalized = _normalize_prompt_skeletons([
        {
            "id": "custom-z",
            "name": "自定义旧范式",
            "content": "旧自定义内容",
            "updated_at": "2026-05-29T10:00:00+00:00",
        },
        {
            "id": "classification-hs-misdeclaration",
            "name": "被误改的默认范式",
            "content": "被误改的默认内容",
            "summary": "错误摘要",
            "violation_type": "错误类型",
            "match_keywords": ["错误关键词"],
            "updated_at": "2026-05-30T10:00:00+00:00",
        },
        {
            "id": "custom-a",
            "name": "自定义新范式",
            "content": "新自定义内容",
            "updated_at": "2026-05-30T12:00:00+00:00",
        },
    ])

    default_count = len(DEFAULT_PROMPT_SKELETONS)
    assert [item["id"] for item in normalized[:default_count]] == [item["id"] for item in DEFAULT_PROMPT_SKELETONS]

    hs_default = next(item for item in normalized if item["id"] == "classification-hs-misdeclaration")
    hs_canonical = next(item for item in DEFAULT_PROMPT_SKELETONS if item["id"] == "classification-hs-misdeclaration")
    assert hs_default["name"] == hs_canonical["name"]
    assert hs_default["content"] == hs_canonical["content"]
    assert hs_default["summary"] == hs_canonical["summary"]
    assert hs_default["violation_type"] == hs_canonical["violation_type"]
    assert hs_default["match_keywords"] == hs_canonical["match_keywords"]

    assert [item["id"] for item in normalized[default_count:]] == ["custom-a", "custom-z"]


def test_declaration_numbers_not_confused_with_hs_codes(tmp_path) -> None:
    service = CaseFindingService(str(tmp_path / "configs"), str(tmp_path / "workspace"))
    illegal_behavior = (
        "经查，当事人涉及020220240000606158、021720240000191626号报关单及随附单据，"
        "申报商品编号为8517703000，实际商品编号应归入3926909090，逃避海关监管。"
    )

    declaration_numbers = service._extract_declaration_numbers(illegal_behavior)
    assert "020220240000606158" in declaration_numbers
    assert "021720240000191626" in declaration_numbers
    # 10 位商品编号（HS code）不得被误判为报关单号
    assert "8517703000" not in declaration_numbers
    assert "3926909090" not in declaration_numbers

    declared_codes, actual_codes = service._extract_hs_code_clue(illegal_behavior)
    assert declared_codes == ["8517703000"]
    assert actual_codes == ["3926909090"]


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
    bundle["task"].setdefault("meta", {})["prompt_mode"] = "legacy"
    prompt = service._build_task_analysis_prompt(username, task["id"], bundle)
    assert "用户确认的分析方案（批量共用方案）" in prompt
    assert "企业范围核查：围绕企业主体与关联收发货人展开核查。" in prompt
    assert analysis_prompt in prompt


def test_case_finding_imports_specified_excel_tasks(tmp_path) -> None:
    import pandas as pd

    service = CaseFindingService(str(tmp_path / "configs"), str(tmp_path / "workspace"))
    username = "tester"
    excel_path = tmp_path / "specified_tasks.xlsx"
    pd.DataFrame([
        {
            "任务名称": "重点商品价格异常监测",
            "分析目标": "价格异常",
            "具体要求": "核查进口单价明显偏低、数量金额不自洽的企业。",
            "优先级": "88",
            "数据源/口径": "进口报关单",
            "输出目录": "delivery/custom",
        },
        {
            "任务名称": "原产地绕行监测",
            "分析目标": "原产地与路径异常",
            "具体要求": "核查重点国别经第三地转运绕行的申报链路。",
            "优先级": "76",
            "数据源/口径": "物流路径与原产地字段",
            "输出目录": "",
        },
    ]).to_excel(excel_path, index=False)

    result = service.import_specified_excel_tasks(username, {"file_path": str(excel_path)})

    assert result["imported_count"] == 2
    assert len(result["task_ids"]) == 2
    tasks = service.list_tasks(username, limit=20)
    assert tasks
    assert all(task["status"] == "draft" for task in tasks)
    assert any("重点商品价格异常监测" in str(task.get("case_title") or "") for task in tasks)
    objectives = [str(task.get("objective") or "") for task in tasks]
    assert all("目标：" in objective and "要求：" in objective for objective in objectives)
    assert all("以案找案" not in objective and "涉案" not in objective for objective in objectives)
    assert all(len(objective) < 180 for objective in objectives)


def test_case_finding_scans_clue_directory_text_documents(tmp_path) -> None:
    service = CaseFindingService(str(tmp_path / "configs"), str(tmp_path / "workspace"))
    username = "tester"
    clue_dir = tmp_path / "clues"
    clue_dir.mkdir()
    (clue_dir / "price-clue.txt").write_text(
        "某类进口商品存在低报价格、单价异常偏低、数量金额不自洽等风险，需要开展监测预警。",
        encoding="utf-8",
    )

    result = service.scan_clue_directory(username, {"directory_path": str(clue_dir)})

    assert result["scanned_count"] == 1
    assert result["imported_count"] == 1
    assert result["task_ids"]
    tasks = service.list_tasks(username, limit=20)
    assert tasks
    assert all(task["status"] == "draft" for task in tasks)
    assert any("线索文档：price-clue" in str(task.get("case_title") or "") for task in tasks)


def test_case_finding_generates_autonomous_monitoring_tasks(tmp_path) -> None:
    service = CaseFindingService(str(tmp_path / "configs"), str(tmp_path / "workspace"))
    username = "tester"

    result = service.generate_autonomous_monitoring_tasks(
        username,
        {
            "topic": "重点商品进口价格与原产地绕行风险",
            "focus": "关注价格异常、原产地路径异常和主体关系异常。",
        },
    )

    assert result["generated_count"] >= 2
    assert result["task_ids"]
    tasks = service.list_tasks(username, limit=20)
    assert tasks
    assert all(task["status"] == "draft" for task in tasks)
    assert any("重点商品进口价格与原产地绕行风险" in str(task.get("case_title") or "") for task in tasks)
    task = tasks[0]
    assert "以案找案" not in str(task.get("title") or "")
    assert len(str(task.get("objective") or "")) < 260
    bundle = service._load_task_execution_bundle(username, task["id"])
    prompt = service._build_task_analysis_prompt(username, task["id"], bundle)
    assert "观天数雨" in prompt
    assert "【案件锚点】" not in prompt
    assert "【匹配范式】" not in prompt


def test_case_finding_can_pause_queued_monitoring_task(tmp_path) -> None:
    service = CaseFindingService(str(tmp_path / "configs"), str(tmp_path / "workspace"))
    username = "tester"
    result = service.generate_autonomous_monitoring_tasks(
        username,
        {"topic": "山东企业进口时间与金额分布", "focus": "关注时间分布、金额集中和异常波动。"},
    )
    task_id = result["task_ids"][0]

    with service._connect(username) as conn:
        conn.execute("UPDATE case_tasks SET status = 'queued', stage = 'queued', progress_label = '已入队，待分析' WHERE id = ?", (task_id,))
        conn.commit()
    paused = service.pause_task(username, task_id)
    assert paused["status"] == "draft"
    task = next(task for task in service.list_tasks(username, limit=20) if task["id"] == task_id)
    assert task["status"] == "draft"
    assert "暂停" in str(task.get("progress_label") or "")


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
    assert "【匹配范式】" in first_result["analysis_prompt"]
    assert "【执行路线】" in first_result["analysis_prompt"]
    assert "低报价格" in first_result["analysis_prompt"]

    initial_tasks = service.list_tasks(username, limit=20)
    assert initial_tasks
    meta = initial_tasks[0].get("meta") or {}
    assert meta.get("case_fingerprint") == "cn:gd-reingest-001"
    assert any("匹配范式" in line for line in meta.get("case_method_lines") or [])
    assert any("相似召回" in line or "召回" in line for line in meta.get("case_specific_angle_lines") or [])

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


def test_case_finding_builds_case_data_feature_profile(tmp_path) -> None:
    config_dir = tmp_path / "configs"
    workspace_dir = tmp_path / "workspace"
    plan_dir = tmp_path / "plans"

    service = CaseFindingService(str(config_dir), str(workspace_dir))
    username = "tester"

    config = service.get_config(username)
    config["queue"]["auto_enqueue"] = False
    config["outputs"]["output_dir"] = str(plan_dir)
    service.save_config(username, config)

    item = {
        "title": "飓风行动进口企业系列案",
        "summary": "进口企业涉嫌低报价格、拆分品名、绕开监管证件及疑似知识产权侵权，存在跨口岸连续作案可能性。",
        "case_no": "HURRICANE-001",
        "enterprise": "飓风样例进口企业",
        "illegal_goods": ["品牌电子配件", "塑料外壳"],
        "hs_code": ["8517703000", "3926909090"],
        "customs_level1": "广东海关",
        "customs_level2": "南沙口岸",
        "publish_date": "2026-05-18",
        "illegal_fact": "当事人通过低报价格、拆分品名、伪报税号、未提交监管证件并弱化品牌标识等方式逃避海关监管。",
        "penalty_result": "追缴税款并处罚。",
        "severity": 92,
    }
    analysis = {
        "analysis_focus": "从监管部门视角识别同类作案手法在数据中的特征规律。",
        "behavior_features": ["低报价格", "拆分品名", "品牌弱化申报", "跨口岸连续申报"],
        "risk_signals": ["逃避监管证件", "知识产权侵权", "团伙作案可能性"],
        "analysis_targets": ["价格异常", "商品归类", "监管证件", "企业关系扩展"],
    }

    result = service.ingest(
        username,
        {
            "source_id": "hurricane-test",
            "force_draft": True,
            "item": item,
            "analysis": analysis,
        },
    )

    assert result["generated_tasks"] >= 1
    assert "【分析入口】" in result["analysis_prompt"]
    assert "证据链" in result["analysis_prompt"]

    task = service.list_tasks(username, limit=20)[0]
    meta = task.get("meta") or {}
    data_feature_lines = meta.get("case_data_feature_lines") or []
    assert any("商品入口" in line for line in data_feature_lines)
    assert any("监管入口" in line for line in data_feature_lines)

    plan_output_path = Path(str(meta.get("plan_output_path") or ""))
    assert plan_output_path.exists()
    plan_text = plan_output_path.read_text(encoding="utf-8")
    assert "## 本案手法与数据特征" in plan_text
    assert "数据特征" in plan_text

    bundle = service._load_task_execution_bundle(username, task["id"])
    # Default prompt mode is "focused": must stay concise and use the new案件卡/范式/入口结构。
    focused_prompt = service._build_task_analysis_prompt(username, task["id"], bundle)
    focused_len = len(focused_prompt)
    assert 200 <= focused_len <= 800, f"focused prompt length {focused_len} out of bound"
    assert "【案件锚点】" in focused_prompt
    assert "【分析入口】" in focused_prompt
    assert "<Answer>" in focused_prompt
    assert "本轮任务目标" not in focused_prompt
    assert "通用骨架" not in focused_prompt

    # Legacy mode preserves the full-length prompt for debugging / fallback.
    bundle["task"].setdefault("meta", {})["prompt_mode"] = "legacy"
    legacy_prompt = service._build_task_analysis_prompt(username, task["id"], bundle)
    assert "分析入口" in legacy_prompt
    assert "执行路线" in legacy_prompt
    assert len(legacy_prompt) > len(focused_prompt)

    report_markdown = service._build_task_report_markdown(
        bundle["task"],
        bundle["item_payload"],
        bundle["item_analysis"],
        bundle["item_similarity"],
        bundle["item_source_meta"],
        bundle.get("hypothesis_title", ""),
        bundle.get("hypothesis_rationale", ""),
        "飓风行动测试报告",
        analysis_summary="测试分析要点",
    )
    assert "## 本案手法与数据特征画像" in report_markdown
    assert "### 数据特征与规律" in report_markdown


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
