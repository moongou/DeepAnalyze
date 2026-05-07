import importlib.util
import json
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation


MODULE_PATH = Path(__file__).resolve().parents[2] / "demo" / "chat" / "marketplace_runtime.py"
MODULE_SPEC = importlib.util.spec_from_file_location("marketplace_runtime_under_test", MODULE_PATH)
assert MODULE_SPEC and MODULE_SPEC.loader
marketplace_runtime = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(marketplace_runtime)


def _tool_context(tool_id: str):
    return {
        "installed_marketplace_items": [
            {
                "id": tool_id,
                "item_type": "tool",
                "enabled": True,
            }
        ]
    }


def test_excel_runtime_edits_workbook(tmp_path):
    output_path = tmp_path / "generated" / "edited.xlsx"
    payload = {
        "kind": "tool",
        "id": "agent_excel",
        "action": "edit_cells",
        "output_path": "generated/edited.xlsx",
        "edits": [{"sheet": "Sheet1", "cell": "B2", "value": "ok"}],
    }

    result = marketplace_runtime.execute_marketplace_code_safe(
        json.dumps(payload),
        str(tmp_path),
        _tool_context("agent_excel"),
    )

    assert "[Marketplace OK]" in result
    assert output_path.exists()
    workbook = load_workbook(output_path)
    assert workbook["Sheet1"]["B2"].value == "ok"
    workbook.close()


def test_word_runtime_appends_docx(tmp_path):
    output_path = tmp_path / "generated" / "edited.docx"
    payload = {
        "kind": "tool",
        "id": "agent_word",
        "action": "append_paragraphs",
        "output_path": "generated/edited.docx",
        "paragraphs": [
            {"text": "标题", "heading_level": 1},
            {"text": "正文第一段"},
        ],
    }

    result = marketplace_runtime.execute_marketplace_code_safe(
        json.dumps(payload),
        str(tmp_path),
        _tool_context("agent_word"),
    )

    assert "[Marketplace OK]" in result
    doc = Document(str(output_path))
    texts = [paragraph.text for paragraph in doc.paragraphs]
    assert "标题" in texts
    assert "正文第一段" in texts


def test_ppt_runtime_appends_slide(tmp_path):
    output_path = tmp_path / "generated" / "edited.pptx"
    payload = {
        "kind": "tool",
        "id": "agent_ppt",
        "action": "append_slide_bullets",
        "output_path": "generated/edited.pptx",
        "title": "风险摘要",
        "bullets": ["发现 1", "发现 2"],
    }

    result = marketplace_runtime.execute_marketplace_code_safe(
        json.dumps(payload),
        str(tmp_path),
        _tool_context("agent_ppt"),
    )

    assert "[Marketplace OK]" in result
    prs = Presentation(str(output_path))
    assert len(prs.slides) == 1
    assert prs.slides[0].shapes.title.text == "风险摘要"


def test_browser_runtime_inspects_local_html(tmp_path):
    html_path = tmp_path / "sample.html"
    html_path.write_text(
        "<html><head><title>Demo</title><meta name='description' content='Test page'></head><body><h1>Hello</h1><a href='https://example.com'>Example</a></body></html>",
        encoding="utf-8",
    )
    payload = {
        "kind": "tool",
        "id": "agent_browser",
        "action": "inspect",
        "path": "sample.html",
    }

    result = marketplace_runtime.execute_marketplace_code_safe(
        json.dumps(payload),
        str(tmp_path),
        _tool_context("agent_browser"),
    )

    assert "[Marketplace OK]" in result
    assert "\"title\": \"Demo\"" in result
    artifacts = sorted(path.name for path in (tmp_path / "generated").glob("browser_sample*"))
    assert artifacts == ["browser_sample.html", "browser_sample.md"]


def test_skill_bridge_materializes_run_artifacts(tmp_path):
    def bridge_runner(skill_id: str, payload):
        assert skill_id == "demo-skill"
        assert payload["context"]["workspace_dir"] == str(tmp_path)
        return {
            "id": "run-1",
            "status": "succeeded",
            "runtime": "python",
            "output": {
                "summary": {
                    "report_markdown": "# ok"
                },
                "message": "done",
            },
            "meta": {
                "skill_id": skill_id,
            },
        }

    payload = {
        "kind": "skill",
        "id": "demo-skill",
        "context": {"foo": "bar"},
    }

    result = marketplace_runtime.execute_marketplace_code_safe(
        json.dumps(payload),
        str(tmp_path),
        {"skill_bridge_runner": bridge_runner},
    )

    assert "[Marketplace OK] kind=skill id=demo-skill" in result
    artifacts = sorted(path.name for path in (tmp_path / "generated").glob("marketplace_skill_demo-skill_*.json"))
    markdowns = sorted(path.name for path in (tmp_path / "generated").glob("marketplace_skill_demo-skill_*.md"))
    assert len(artifacts) == 1
    assert len(markdowns) == 1