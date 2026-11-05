"""Real execution evidence keeps canonical modified files inside generated/."""
import hashlib
import json
import os
import shutil

import pytest

from analysis_task_runtime import AnalysisTaskRuntime
from task_execution import TaskExecutionStore
from test_task_tree_loop import replay


@pytest.mark.parametrize('relative', [
    'generated/正式报告.md',
    'generated/真实子目录/正式报告.md',
    'inputs/原始说明.md',
    'generated-other/同名前缀说明.md',
])
def test_modified_file_evidence_preserves_real_generated_path_or_copies_external(tmp_path, relative):
    workspace = tmp_path / 'work'
    generated = workspace / 'generated'
    generated.mkdir(parents=True)
    original = workspace / relative
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_text('# 执行前报告')
    plan = {'tasks': [{'id': 'report', 'name': '修订正式报告', 'requirements': [
        {'id': 'markdown', 'text': '正式Markdown报告', 'kind': 'artifact', 'artifact_suffix': '.md'},
    ]}]}
    runtime = AnalysisTaskRuntime(TaskExecutionStore(tmp_path / 'configs'), 'alice', 's',
                                  'run', workspace, plan=plan)

    def execute(code, directory):
        original.write_text('# 本轮实际修订报告\n\n保留真实业务内容与图表引用。')
        return '报告修订成功'

    def snapshot(_):
        return {original: (original.stat().st_size, original.stat().st_mtime_ns)}

    start = '<TaskProgress>{"action":"start","task_id":"report"}</TaskProgress><Code>print(1)</Code>'
    complete = '<TaskProgress>' + json.dumps({'action': 'complete', 'task_id': 'report',
        'requirement_results': [{'requirement_id': 'markdown', 'evidence_ids': ['e1'],
                                 'conclusion': '以本轮实际文件作为报告证据'}]}) + '</TaskProgress><Answer>报告完成</Answer>'
    overrides = dict(task_runtime=runtime, active_sources=[], Chinese_matplot_str='',
        _extract_executable_blocks=lambda _: [{'code': 'print(1)', 'language': 'python'}],
        _rewrite_file_paths=lambda code, _, **kwargs: code, normalize_artifact_literals=lambda code, _: code,
        _truncate_history_text=lambda text, _: text, _collect_workspace_file_state=snapshot,
        execute_code_safe=execute, run_with_progress=lambda operation: iter([('result', operation())]),
        detect_and_record_error=lambda *_: {}, _promote_pending_error_after_success=lambda *_: None,
        trim_text_for_budget=lambda text, **_: text, os=os, initial_workspace=set(), workspace=[],
        WORKSPACE_DIR=str(workspace), GENERATED_DIR=str(generated), username='alice',
        build_download_url=lambda path: '/files/' + path, shutil=shutil, uniquify_path=lambda path: path)

    state, output, _ = replay('interactive', [start, complete], selected=True, overrides=overrides)

    inside_generated = original.is_relative_to(generated)
    expected = original if inside_generated else generated / f'{original.stem}_modified{original.suffix}'
    artifact = runtime.ledger['evidence'][0]['artifacts'][0]
    assert state['status'] == 'completed' and runtime.all_completed()
    assert artifact['path'] == expected.relative_to(workspace).as_posix()
    assert artifact['sha256'] == hashlib.sha256(original.read_bytes()).hexdigest()
    assert expected.name in output
    assert original.exists()
    if inside_generated:
        assert not tuple(generated.glob('*_modified.md'))
    else:
        assert expected.read_bytes() == original.read_bytes()
