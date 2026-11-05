"""Exercise the real report export route without backend startup side effects."""
import ast
from datetime import datetime
import logging
import os
from pathlib import Path
import re
import traceback
import tempfile
from typing import Any, Dict, List, Optional
from types import SimpleNamespace

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
import pytest

from business_knowledge.api_limits import make_rate_limiter
from task_execution import inspect_artifact
from report_filenames import safe_report_filename_stem


@pytest.fixture
def exports(tmp_path):
    names = {
        "export_report", "_save_md", "uniquify_path", "_select_best_generated_report_markdown",
        "_report_file_fingerprint", "_safe_report_filename_stem", "_validate_report_export",
        "_report_export_markdown", "_write_report_exports", "_build_report_base_name",
        "_enhance_pdf_report_in_place",
    }
    source = ast.parse(Path(__file__).with_name("backend.py").read_text())
    functions = [node for node in source.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    def session_dir(session, owner):
        if not isinstance(session, str) or not re.fullmatch(r"[\w.-]+", session) or session in (".", ".."):
            raise HTTPException(400, "会话标识无效。")
        return str(workspace / owner / session)
    namespace = {
        "app": FastAPI(), "Body": Body, "Request": Request, "HTTPException": HTTPException,
        "JSONResponse": JSONResponse, "Path": Path, "os": os, "re": re,
        "datetime": datetime, "traceback": traceback, "logging": logging,
        "tempfile": tempfile,
        "Dict": Dict, "List": List, "Optional": Optional, "Any": Any,
        "normalize_analysis_language": lambda value: value,
        "get_current_user_from_token": lambda request: request.headers.get("x-test-owner"),
        "get_session_workspace": session_dir,
        "_extract_sections_from_messages": lambda messages, **_: messages[-1]["content"] if messages else "",
        "_derive_report_title": lambda messages, **_: messages[-1]["content"],
        "_build_report_cover_note": lambda *_, **__: None,
        "_load_analysis_history_index": lambda _: {"runs": []},
        "_parse_analysis_history_timestamp": lambda value: datetime.fromisoformat(value) if value else None,
        "_report_export_rate_limit": make_rate_limiter(),
        "_safe_report_filename_stem": safe_report_filename_stem,
        "TASK_EXECUTION_STORE": SimpleNamespace(load=lambda *_: None),
        "inspect_artifact": inspect_artifact,
        "_REPORT_FILENAME_STEM_MAX_BYTES": 180, "_REPORT_EXPORTS_PER_MINUTE": 6,
        "build_download_url": lambda path: "/workspace-files/" + path,
        **{f"_save_{kind}": (lambda *_, **__: None) for kind in ("pdf", "docx", "pptx", "xlsx")},
    }
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    module = ast.fix_missing_locations(ast.Module(body=[future, *functions], type_ignores=[]))
    exec(compile(module, "report-export-test", "exec"), namespace)
    return TestClient(namespace["app"]), namespace, workspace


def export(client, **overrides):
    body = {"messages": [{"role": "assistant", "content": "# 当前报告\n\n完整分析正文。"}],
            "title": "分析报告", "session_id": "s", "username": "alice", "report_types": ["md"]}
    return client.post("/export/report", json={**body, **overrides}, headers={"x-test-owner": "alice"})


@pytest.mark.parametrize("title", ["任务说明" * 1000, "analysis " * 1000, "分布e\u0301" * 800],
                         ids=["chinese", "english", "combining-unicode"])
def test_long_titles_export_full_text_with_a_bounded_unicode_filename(exports, title):
    client, _, workspace = exports
    response = export(client, title=title)
    assert response.status_code == 200, response.text
    path = workspace / "alice" / "s" / "generated" / response.json()["md"]
    assert len(path.name.encode("utf-8")) <= 220
    assert path.read_text() == "# 当前报告\n\n完整分析正文。"


def test_existing_markdown_exports_without_set_snapshot_failure_or_overwrite(exports):
    client, namespace, workspace = exports
    generated = workspace / "alice" / "s" / "generated"
    generated.mkdir(parents=True)
    original = generated / "report.md"
    original.write_text("# 已保存报告\n\n有图表引用。")
    namespace["TASK_EXECUTION_STORE"] = SimpleNamespace(load=lambda *_: {
        "run_status": "completed", "active_run_id": "current",
        "evidence": [{"success": True, "run_id": "current",
                      "artifacts": [inspect_artifact(generated.parent, original)]}]})
    response = export(client)
    assert response.status_code == 200, response.text
    assert (generated / response.json()["md"]).read_text() == original.read_text()
    assert original.read_text() == "# 已保存报告\n\n有图表引用。"


def test_old_markdown_cannot_replace_current_run_partial_report(exports):
    client, namespace, workspace = exports
    generated = workspace / "alice" / "s" / "generated"
    generated.mkdir(parents=True)
    old = generated / "report.md"
    old.write_text("# 旧报告\n\n全部完成（旧版本）。")
    os.utime(old, (1, 1))
    namespace["_load_analysis_history_index"] = lambda _: {"runs": [
        {"session_id": "s", "started_at": "2026-10-21T22:19:20"}]}
    response = export(client)
    assert response.status_code == 200, response.text
    content = (generated / response.json()["md"]).read_text()
    assert "当前报告" in content
    assert "旧版本" not in content


@pytest.mark.parametrize("state", ["partial", "wrong-run", "changed-hash", "no-history"])
def test_unproven_saved_report_never_overrides_current_conversation(exports, state):
    client, namespace, workspace = exports
    generated = workspace / "alice" / "s" / "generated"
    generated.mkdir(parents=True)
    old = generated / "report.md"
    old.write_text("# 旧报告\n\n旧的完成声明。")
    artifact = inspect_artifact(generated.parent, old)
    ledger = {"run_status": "partial" if state == "partial" else "completed", "active_run_id": "current",
              "evidence": [{"success": True, "run_id": "old" if state == "wrong-run" else "current",
                            "artifacts": [{**artifact, "sha256": "outdated"} if state == "changed-hash" else artifact]}]}
    namespace["TASK_EXECUTION_STORE"] = SimpleNamespace(load=lambda *_: None if state == "no-history" else ledger)
    response = export(client)
    assert response.status_code == 200, response.text
    text = (generated / response.json()["md"]).read_text()
    assert "当前报告" in text and "旧的完成声明" not in text


def test_unreadable_ledger_still_exports_current_messages(exports):
    client, namespace, _ = exports
    def load(*args):
        raise ValueError("private ledger unreadable")
    namespace["TASK_EXECUTION_STORE"] = SimpleNamespace(load=load)
    assert export(client).status_code == 200


def test_authenticated_owner_is_required_and_client_cannot_select_other_accounts(exports):
    client, _, workspace = exports
    response = client.post("/export/report", json={"session_id": "s"})
    assert response.status_code == 401
    assert tuple(workspace.iterdir()) == ()
    assert export(client, username="bob").status_code == 403
    assert not (workspace / "bob").exists()
    response = export(client, username="default")
    assert response.status_code == 200
    assert "/alice/s/" in response.json()["download_urls"]["md"]
    assert not (workspace / "default").exists()


@pytest.mark.parametrize("invalid", [
    {"title": 100}, {"messages": "bad"}, {"messages": [None]},
    {"messages": [{"role": "assistant", "content": {}}]},
    {"report_types": "pdf"}, {"report_types": ["unknown"]},
    {"session_id": None}, {"session_id": ""},
])
def test_invalid_export_input_is_a_client_error(exports, invalid):
    assert export(exports[0], **invalid).status_code == 400


def test_storage_failure_does_not_disclose_paths(exports):
    client, namespace, _ = exports
    def fail(*args):
        raise OSError("/private/account/confidential")
    namespace["_save_md"] = fail
    response = export(client)
    assert response.status_code == 500
    assert "/private" not in response.text
    assert "报告" in response.json()["detail"]


def test_same_title_twice_preserves_both_exports(exports):
    client, _, workspace = exports
    first = export(client).json()["md"]
    second = export(client).json()["md"]
    assert first != second
    assert all((workspace / "alice" / "s" / "generated" / name).is_file() for name in (first, second))


def test_report_export_rate_limit_applies_before_additional_writes(exports):
    client, _, workspace = exports
    responses = [export(client) for _ in range(7)]
    assert responses[-1].status_code == 429
    assert len(tuple((workspace / "alice" / "s" / "generated").glob("*.md"))) == 6


def test_generated_directory_symlink_cannot_redirect_report_output(exports, tmp_path):
    client, _, workspace = exports
    session = workspace / "alice" / "s"
    session.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (session / "generated").symlink_to(outside, target_is_directory=True)
    assert export(client).status_code == 400
    assert tuple(outside.iterdir()) == ()


def test_automatic_report_filename_also_limits_a_long_markdown_heading(exports):
    _, namespace, _ = exports
    name = namespace["_build_report_base_name"]([{"content": "完整标题" * 300}])
    assert len(name.encode("utf-8")) <= 180


def test_requested_format_failure_does_not_report_success(exports):
    client, _, workspace = exports
    response = export(client, report_types=["pdf"])
    assert response.status_code == 500
    assert "PDF" in response.json()["detail"]
    assert len(tuple((workspace / "alice" / "s" / "generated").glob("*.md"))) == 1


def test_pdf_enhancement_uses_short_temp_name_and_preserves_old_report_on_failure(exports, tmp_path):
    _, namespace, _ = exports
    target = tmp_path / ("a" * 245 + ".pdf")
    target.write_bytes(b"old report")
    def render(markdown, path, **kwargs):
        assert len(Path(path).name.encode("utf-8")) < 100
        Path(path).write_bytes(b"new report")
        return True
    namespace["generate_pdf_module"] = render
    assert namespace["_enhance_pdf_report_in_place"](target, "# Report")
    assert target.read_bytes() == b"new report"
    namespace["generate_pdf_module"] = lambda *args, **kwargs: False
    assert not namespace["_enhance_pdf_report_in_place"](target, "# Report")
    assert target.read_bytes() == b"new report"
    assert not tuple(tmp_path.glob(".report-enhance-*"))


def test_long_chinese_title_exports_pdf_word_with_actual_charts(exports):
    from PIL import Image
    from pypdf import PdfReader
    from zipfile import ZipFile
    from pdf_utils import generate_pdf
    from docx_utils import generate_docx
    client, namespace, workspace = exports
    generated = workspace / "alice" / "s" / "generated"
    generated.mkdir(parents=True)
    for index in range(2):
        Image.new("RGB", (80, 40), (index * 80, 100, 200)).save(generated / f"chart{index}.png")
    names = {"_save_pdf", "_save_pdf_with_reportlab", "_save_docx", "_pdf_has_visible_content"}
    functions = [node for node in ast.parse(Path(__file__).with_name("backend.py").read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace.update({"generate_pdf_module": generate_pdf, "generate_docx_module": generate_docx,
                      "_save_pdf_with_r": lambda *args: None})
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[future, *functions], type_ignores=[])),
                 "report-export-real-renderers", "exec"), namespace)
    markdown = "# 分析报告\n\n" + "\n\n".join(f"图{i + 1}：业务图表\n![图{i + 1}](chart{i}.png)" for i in range(2))
    response = export(client, title="完整任务说明" * 1000, report_types=["pdf", "docx"],
                      messages=[{"role": "assistant", "content": markdown}])
    assert response.status_code == 200, response.text
    paths = {kind: generated / response.json()[kind] for kind in ("md", "pdf", "docx")}
    assert all(len(path.name.encode("utf-8")) <= 220 for path in paths.values())
    images = {name for page in PdfReader(paths["pdf"]).pages
              for name, item in page.get("/Resources", {}).get("/XObject", {}).items()
              if item.get_object().get("/Subtype") == "/Image"
              and (item.get_object().get("/Width"), item.get_object().get("/Height")) == (80, 40)}
    assert len(images) == 2
    with ZipFile(paths["docx"]) as archive:
        assert len([name for name in archive.namelist() if name.startswith("word/media/")]) == 2
