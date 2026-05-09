from analytics_service import _render_report


def test_render_report_uses_enhanced_sections():
    sample = {
        "depth": "deep",
        "overview": {
            "row_count": 120,
            "column_count": 8,
            "numeric_columns": ["amount", "tax"],
            "category_columns": ["port", "risk_level"],
        },
        "quality": {
            "status": "warn",
            "completeness": 0.92,
            "duplicate_ratio": 0.06,
        },
        "numeric_summary": {
            "available": True,
            "rows": [{"column": "amount"}, {"column": "tax"}],
        },
        "category_summary": {
            "available": True,
            "top_values": {"port": [{"value": "A", "count": 10}]},
        },
        "correlation": {
            "available": True,
            "top_pairs": [{"left": "amount", "right": "tax", "correlation": 0.81}],
        },
        "group_by": {
            "available": True,
            "group_columns": ["port"],
            "rows": [{"port": "A", "amount_mean": 12.3}],
        },
        "time_trend": {
            "available": True,
            "time_column": "created_at",
            "metric": "amount",
            "points": [{"created_at": "2024-01-01", "amount": 1.0}],
        },
        "anomaly_scan": {
            "available": True,
            "findings": [{"column": "amount", "anomaly_count": 3, "anomaly_ratio": 0.025}],
        },
    }

    report = _render_report(sample)

    assert "# DeepAnalyze Analytics Report" in report
    assert "## 执行摘要" in report
    assert "## 数据概览与分析口径" in report
    assert "## 关键指标与总体发现" in report
    assert "## 专题分析与证据链" in report
    assert "## 建议与下一步" in report
    assert "## 完成的工作与交付清单" in report
    assert "完整度 92.0%" in report
    assert "相关系数约为 0.810" in report


def test_workflow_plan_tracks_selected_tools(client, auth_headers):
    resp = client.post(
        "/v1/analysis-workflows/plan",
        json={
            "objective": "Inspect marketplace integrations",
            "preferred_depth": "standard",
            "selected_skills": ["intsig-textin-xparse-parser"],
            "selected_tools": ["markdown2pdf", "agent_browser", "agent_word", "agent_ppt"],
        },
        headers=auth_headers,
    )

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["selected_tools"] == ["markdown2pdf", "agent_browser", "agent_word", "agent_ppt"]
    step_ids = [step["id"] for step in payload["steps"]]
    assert "tool-check-markdown2pdf" in step_ids
    assert "tool-check-agent_browser" in step_ids
    assert "tool-check-agent_word" in step_ids
    assert "tool-check-agent_ppt" in step_ids