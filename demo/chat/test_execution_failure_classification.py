"""Keep successful subprocess output separate from actual execution failures."""

import ast
import os
from pathlib import Path
import re
import shutil

import pytest

from test_task_tree_loop import _tracked_runtime, replay


def diagnostic_detector():
    source = ast.parse(Path(__file__).with_name("backend.py").read_text())
    function = next(
        node for node in source.body
        if isinstance(node, ast.FunctionDef) and node.name == "detect_and_record_error"
    )
    environment = {
        "re": re,
        "_is_obsolete_yutu_runtime_error": lambda *_: False,
        "compute_error_hash": lambda *_: "synthetic-error",
        "get_error_by_hash": lambda *_: True,
    }
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
    exec(compile(module, "<diagnostic detector>", "exec"), environment)
    return environment["detect_and_record_error"]


def replay_execution(tmp_path, execution_output, detector=None):
    runtime, _ = _tracked_runtime(tmp_path)
    workspace = tmp_path / "work"
    generated = workspace / "generated"
    generated.mkdir(parents=True)
    artifact = generated / "result.csv"

    def execute(*_):
        artifact.write_text("id\n001\n")
        return execution_output

    def snapshot(_):
        return {artifact: (artifact.stat().st_size, 1)} if artifact.exists() else {}

    first = '<TaskProgress>{"action":"start","task_id":"t"}</TaskProgress><Code>print(1)</Code>'
    final = (
        '<TaskProgress>{"action":"complete","task_id":"t","requirement_results":'
        '[{"requirement_id":"r","evidence_ids":["e1"],"conclusion":"实际清单"}]}'
        '</TaskProgress><Answer>分析完成</Answer>'
    )
    overrides = {
        "task_runtime": runtime, "active_sources": [], "Chinese_matplot_str": "",
        "_extract_executable_blocks": lambda _: [{"code": "print(1)", "language": "python"}],
        "_rewrite_file_paths": lambda code, _, **kwargs: code,
        "normalize_artifact_literals": lambda code, _: code,
        "_truncate_history_text": lambda text, _: text,
        "_collect_workspace_file_state": snapshot,
        "execute_code_safe": execute,
        "run_with_progress": lambda operation: iter([("result", operation())]),
        "detect_and_record_error": detector or diagnostic_detector(),
        "_promote_pending_error_after_success": lambda *_: None,
        "trim_text_for_budget": lambda text, **_: text,
        "os": os, "initial_workspace": set(), "workspace": [],
        "WORKSPACE_DIR": str(workspace), "GENERATED_DIR": str(generated), "username": "alice",
        "build_download_url": lambda path: "/files/" + path,
        "shutil": shutil, "uniquify_path": lambda path: path,
    }
    state, _, events = replay("interactive", [first] + [final] * 4, selected=True, overrides=overrides)
    execution_event = next(event for event in events if event["event"] == "code_execution_completed")
    return state, runtime, execution_event


@pytest.mark.parametrize("output", [
    "跳过字体 bad.ttf RuntimeError\n已生成两张图表\n",
    "已捕获：\nTraceback (most recent call last):\nValueError: skipped\n已继续完成\n",
    "error_rate=0.12\n清单已保存\n",
])
def test_successful_execution_with_error_words_can_complete_acceptance(tmp_path, output):
    state, runtime, event = replay_execution(tmp_path, output)

    assert runtime.ledger["evidence"][0]["success"] is True
    assert event["details"]["has_error"] is False
    assert state["status"] == "completed" and runtime.all_completed()


@pytest.mark.parametrize("output", [
    "[Error]: Python process exited with exit code 1\nSuccessfully saved\nOK",
    "[Timeout]: execution exceeded 120 seconds",
    "[R Error]: R process exited with exit code 1\nSuccessfully saved",
    "[R Timeout]: execution exceeded 120 seconds",
    "[SQL Error]: query failed\nSuccessfully saved",
    "[Marketplace Error]: tool failed\nSuccessfully saved",
    "[SQL-first Guard]: SQL must run before Python access",
])
def test_explicit_execution_failures_keep_failed_evidence(tmp_path, output):
    state, runtime, event = replay_execution(tmp_path, output)

    assert runtime.ledger["evidence"][0]["success"] is False
    assert event["details"]["has_error"] is True
    assert state["status"] == "warning" and not runtime.all_completed()


def test_explicit_failure_remains_failed_when_diagnostic_recorder_raises(tmp_path):
    def broken_detector(*_):
        raise RuntimeError("synthetic diagnostic failure")

    _, runtime, event = replay_execution(tmp_path, "[Error]: execution failed", broken_detector)

    assert runtime.ledger["evidence"][0]["success"] is False
    assert event["details"]["has_error"] is True
