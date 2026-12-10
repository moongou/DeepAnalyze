"""Replay real bot_stream control flow with deterministic model streams (no DB/model calls)."""
import ast
import shutil
import pytest
import json
import queue
import re
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from llm_stream_progress import StreamProgress, content_wait_timeout
from artifact_paths import build_artifact_context
from task_tree_protocol import TaskTreeStream, parse_task_tree, task_tree_action
from analysis_task_runtime import ControlStream


def replay(mode, replies, selected=False, progress_events=None, overrides=None):
    source = ast.parse(Path(__file__).with_name('backend.py').read_text())
    bot = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == 'bot_stream')
    loop = next(n for n in bot.body if isinstance(n, ast.While))
    setup = ast.parse('''
finished = False
round_count = 0
assistant_reply = ''
consecutive_empty_llm_rounds = 0
invalid_tasktree_rounds = 0
waiting_for_task_selection = False
history_final_status = 'completed'
history_final_message = ''
''').body
    end = ast.parse("yield {'status':history_final_status,'waiting':waiting_for_task_selection,'rounds':round_count,'reply':assistant_reply}").body
    fn = ast.FunctionDef(name='run', args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]), body=setup+[loop]+end, decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[]))
    responses = iter(replies)
    events = []
    def complete(*_, **_kwargs):
        text = next(responses)
        if not isinstance(text, str):
            return iter(text)
        return iter([SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason=None,delta=SimpleNamespace(content=text))]), SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',delta=SimpleNamespace(content=None))])])
    def progress_runner(operation, interval=5, **_kwargs):
        for elapsed in progress_events or []:
            yield ('progress', elapsed)
        yield ('result', operation(threading.Event()))
    env = dict(globals(), MAX_AGENT_ROUNDS=5, MAX_EMPTY_LLM_ROUNDS=2,
        messages=[{'role':'user','content':'用户选择了以下分析任务：1' if selected else '分析分布'}],
        dialect_contexts=(), analysis_mode=mode, analysis_history_settings={}, session_id='test', WORKSPACE_DIR='/tmp',
        task_runtime=None,
        analysis_language='zh-CN',
        history_recorder=SimpleNamespace(log=lambda **kw:events.append(kw)),
        SESSION_GUIDANCE={}, llm_model='stub', llm_client=None,runtime_provider={},effective_temperature=0,
        _normalize_messages_for_llm_request=lambda x:x, _provider_supports_vllm_controls=lambda _:False,
        _sanitize_model_provider_for_history=lambda _: {}, _create_chat_completion_with_retry=complete,
        _create_llm_stream_with_progress_events=progress_runner,
        _has_user_task_selection=lambda _:selected, time_module=time, run_with_progress=progress_runner,
        normalize_analysis_language=lambda value: value,
        _build_streaming_answer_error=lambda message: f"<Answer>{message}</Answer>",
        table_catalog_helper_dir='', _table_catalog_python_prelude=lambda directory: '')
    env = {**env, **(overrides or {})}
    exec(compile(module, '<actual bot_stream loop>', 'exec'),env)
    output = list(env['run']())
    return output[-1], ''.join(output[:-1]), events


def test_failure_is_reported_without_leaking_exception_metadata():
    class Failure(RuntimeError):
        error_code = 'SECRET=BAD'
        trace_url = 'https://private.local/?token=BAD'

    def fail(*args, **kwargs):
        raise Failure('request failed')

    state, output, events = replay('interactive', [], overrides={
        'runtime_provider': {'providerType': 'openai'}, '_create_chat_completion_with_retry': fail})
    event = next(item for item in events if item['event'] == 'llm_request_failed')
    assert state['status'] == 'failed'
    assert event['details'] == {'round': 1}
    assert output.endswith('<Answer>request failed</Answer>')
    assert 'BAD' not in output and 'BAD' not in str(event)


def test_stop_can_remove_tasktree_closing_tag():
    tree = '<TaskTree>{"tasks":[{"id":"1","name":"分析"}]}'
    state, output, _ = replay('interactive', [tree])

    assert state['waiting'] and state['rounds'] == 1 and output.count('<TaskTree>') == 1


def test_model_request_keeps_existing_output_budget():
    calls = []
    def completion(_client, kwargs, **_other):
        calls.append(kwargs)
        return iter([SimpleNamespace(usage=None, choices=[SimpleNamespace(
            finish_reason=None, delta=SimpleNamespace(content='<Answer>完成</Answer>'))])])
    state, _, _ = replay('interactive', [], selected=True, overrides={
        'runtime_provider': {'providerType': 'openai'}, '_create_chat_completion_with_retry': completion})

    assert state['rounds'] == 1
    assert 'max_tokens' not in calls[0]
    assert '</Code>' in calls[0]['stop'] and '</TaskTree>' in calls[0]['stop']


def test_selected_database_discovery_guidance_is_analysis_only_and_on_demand():
    source = ast.parse(Path(__file__).with_name('backend.py').read_text())
    helper = next((node for node in source.body if isinstance(node, ast.FunctionDef)
                   and node.name == '_database_discovery_context'), None)
    assert helper is not None
    namespace = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[helper], type_ignores=[])),
                 '<database discovery guidance>', 'exec'), namespace)
    build = namespace['_database_discovery_context']

    assert build([], 'zh-CN') is None
    message = build([{'id': 'one'}, {'id': 'two', 'config': {'database': 'b'}}], 'zh-CN')
    assert message['role'] == 'system'
    for phrase in ('只读元数据', '任务计划', '选择后', '实际表和字段', '数据源', '受阻'):
        assert phrase in message['content']
    english = build([{'id': 'one'}], 'en')['content']
    assert 'read-only metadata' in english and 'selected source' in english

    bot = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == 'bot_stream')
    assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == '_database_discovery_context' for node in ast.walk(bot))
    plain_chat = Path(__file__).with_name('plain_chat.py').read_text()
    assert '_database_discovery_context' not in plain_chat


def test_real_full_agent_list_plan_does_not_end_analysis():
    state, output, events = replay('full_agent', ['<TaskTree>\n- 分布\n', '<Answer>分析完成，已提供结论。</Answer>'])
    assert state['rounds'] == 2
    assert '<Answer>分析完成' in output
    assert '<TaskTree>' not in output
    assert any(e['event']=='tasktree_ignored_during_execution' for e in events)


def test_invalid_interactive_tree_repaired_before_display():
    tree = '<TaskTree>{"tasks":[{"id":"1","name":"分布"}]}</TaskTree>'
    state, output, _ = replay('interactive', ['<TaskTree>- 分布\n<Code>print(1)', tree])
    assert state['status'] == 'waiting_input'
    assert state['rounds'] == 2
    assert output.count('<TaskTree>') == 1
    assert 'print(1)' not in output
    assert '</Answer>' not in output


def test_selected_tasks_continue_instead_of_reopening_dialog():
    state, output, _ = replay('interactive', ['<TaskTree>{"tasks":[{"name":"分布"}]}', '<Answer>完成</Answer>'],selected=True)
    assert state['rounds'] == 2
    assert '<TaskTree>' not in output
    assert '<Answer>完成</Answer>' in output


def test_repair_failure_is_bounded():
    state, output, _ = replay('interactive', ['<TaskTree>bad', '<TaskTree>bad'])
    assert state['status'] == 'warning'
    assert state['rounds'] == 2
    assert '<TaskTree>' not in output


def test_empty_auto_response_recovers_without_switching_to_interactive():
    state, output, events = replay('full_agent', ['', '<Answer>完成</Answer>'])
    assert state['rounds'] == 2
    assert '<Answer>完成</Answer>' in output
    assert any(e['event'] == 'llm_empty_round_recovery_prompt_injected' for e in events)


def test_llm_stream_creation_emits_progress_before_first_token():
    state, output, events = replay('interactive', ['<Answer>完成</Answer>'], selected=True, progress_events=[5, 10])
    assert state['rounds'] == 1
    assert '正在建立模型流式连接' in output
    assert '<Answer>完成</Answer>' in output
    assert [e['event'] for e in events].count('llm_stream_connection_waiting') == 2


def test_reasoning_stream_past_120_seconds_executes_selected_code():
    import os
    ticks = {'now': 0}
    class TimedQueue(queue.Queue):
        def get(self, *args, **kwargs):
            item = super().get(*args, **kwargs)
            ticks['now'] += 1
            return item
    def chunk(content=None, reasoning=None):
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(
            finish_reason=None, delta=SimpleNamespace(content=content, reasoning_content=reasoning))])
    chunks = [chunk(reasoning='private') for _ in range(125)] + [chunk('<Code>print(1)</Code>')]
    executed = []
    def execute(code, _workspace):
        executed.append(code)
        return '1'
    overrides = dict(
        queue=SimpleNamespace(Queue=TimedQueue, Empty=queue.Empty, Full=queue.Full),
        time_module=SimpleNamespace(monotonic=lambda:ticks['now'], time=lambda:ticks['now']),
        active_sources=[], Chinese_matplot_str='',
        _extract_executable_blocks=lambda _: [{'code':'print(1)', 'language':'python'}],
            _rewrite_file_paths=lambda code,_,**_kwargs:code, normalize_artifact_literals=lambda code,_:code,
        _truncate_history_text=lambda text,_:text, _collect_workspace_file_state=lambda _: {},
        execute_code_safe=execute, run_with_progress=lambda operation:iter([('result',operation())]),
        detect_and_record_error=lambda *_:{}, _promote_pending_error_after_success=lambda *_:None,
        trim_text_for_budget=lambda text,**_:text,
        os=SimpleNamespace(path=os.path,listdir=lambda _:[]), initial_workspace=set(), workspace=[],
    )
    state, output, events = replay('interactive', [chunks, '<Answer>完成</Answer>'], selected=True, overrides=overrides)
    assert executed == ['\nprint(1)']
    assert state['status'] == 'completed'
    assert '<Execute>' in output and '<Answer>完成</Answer>' in output
    assert len([e for e in events if e['event']=='llm_stream_heartbeat']) >= 24
    assert any(e['event']=='llm_reasoning_activity' for e in events)
    assert 'private' not in output + str(events)


def test_continuous_metadata_is_bounded_in_real_stream_loop():
    ticks = {'now': 0}
    class TimedQueue(queue.Queue):
        def get(self, *args, **kwargs):
            item = super().get(*args, **kwargs)
            ticks['now'] += 5
            return item
    chunks = [SimpleNamespace(usage=None, choices=[]) for _ in range(100)]
    state, output, events = replay('interactive', [chunks], selected=True, overrides={
        'queue':SimpleNamespace(Queue=TimedQueue, Empty=queue.Empty, Full=queue.Full),
        'time_module':SimpleNamespace(monotonic=lambda:ticks['now'], time=lambda:ticks['now']),
    })
    assert state['status'] == 'failed'
    assert ticks['now'] == 300
    assert any(e['event']=='llm_content_wait_timeout' for e in events)
    assert '300 秒' in output


def _tracked_runtime(tmp_path, with_plan=True):
    from analysis_task_runtime import AnalysisTaskRuntime
    from task_execution import TaskExecutionStore
    plan = {'tasks': [{'id': 't', 'name': '清单', 'requirements': [
        {'id': 'r', 'text': '实际清单', 'kind': 'artifact', 'columns': ['id'], 'min_rows': 1},
    ]}]}
    runtime = AnalysisTaskRuntime(TaskExecutionStore(tmp_path / 'configs'), 'alice', 's',
                                  'run', tmp_path / 'work', plan=plan if with_plan else None)
    return runtime, plan


def test_real_loop_holds_unverified_final_answer_and_returns_truthful_partial(tmp_path):
    runtime, _ = _tracked_runtime(tmp_path)
    state, output, _ = replay('interactive', ['<Answer>全任务已完美交付</Answer>'] * 2,
                              selected=True, overrides={'task_runtime': runtime})
    assert state['status'] == 'warning'
    assert '全任务已完美交付' not in output
    assert '部分完成' in output and '尚未通过' in output


def test_real_full_agent_registers_plan_without_reopening_selection(tmp_path):
    runtime, plan = _tracked_runtime(tmp_path, with_plan=False)
    state, output, events = replay('full_agent', [
        '<TaskTree>' + json.dumps(plan) + '</TaskTree>', '<Answer>全部完成</Answer>', '<Answer>全部完成</Answer>',
    ], overrides={'task_runtime': runtime})
    assert runtime.ledger is not None
    assert state['rounds'] == 3 and not state['waiting']
    assert '<TaskTree>' not in output and '部分完成' in output
    assert any(event['event'] == 'task_plan_registered' for event in events)


def test_real_loop_never_executes_unattributed_code(tmp_path):
    runtime, _ = _tracked_runtime(tmp_path)
    state, output, _ = replay('interactive', ['<Code>print(1)</Code>'] * 4, selected=True,
        overrides={'task_runtime': runtime, '_extract_executable_blocks': lambda _: pytest.fail('unattributed execution')})
    assert state['status'] == 'warning'
    assert runtime.ledger['evidence'] == []


def test_real_loop_successful_task_uses_actual_execution_evidence(tmp_path):
    import os
    runtime, _ = _tracked_runtime(tmp_path)
    workspace = tmp_path / 'work'
    workspace.mkdir()
    (workspace / 'generated').mkdir()
    output_file = workspace / 'result.csv'
    execute_calls = []

    def execute(code, directory):
        execute_calls.append(code)
        output_file.write_text('id\n001\n')
        return '清单已保存'

    def snapshot(_):
        return {output_file: (output_file.stat().st_size, 1)} if output_file.exists() else {}

    first = '<TaskProgress>{"action":"start","task_id":"t"}</TaskProgress><Code>print(1)</Code>'
    final = '<TaskProgress>{"action":"complete","task_id":"t","requirement_results":[{"requirement_id":"r","evidence_ids":["e1"],"conclusion":"已生成实际清单"}]}</TaskProgress><Answer>分析完成</Answer>'
    overrides = dict(task_runtime=runtime, active_sources=[], Chinese_matplot_str='',
        _extract_executable_blocks=lambda _: [{'code': 'print(1)', 'language': 'python'}],
        _rewrite_file_paths=lambda code, _, **kwargs: code, normalize_artifact_literals=lambda code, _: code,
        _truncate_history_text=lambda text, _: text, _collect_workspace_file_state=snapshot,
        execute_code_safe=execute, run_with_progress=lambda operation: iter([('result', operation())]),
        detect_and_record_error=lambda *_: {}, _promote_pending_error_after_success=lambda *_: None,
        trim_text_for_budget=lambda text, **_: text, os=os, initial_workspace=set(), workspace=[],
        WORKSPACE_DIR=str(workspace), GENERATED_DIR=str(workspace / 'generated'), username='alice',
        build_download_url=lambda path: '/files/' + path, shutil=shutil, uniquify_path=lambda path:path,
    )
    state, output, events = replay('interactive', [first, final], selected=True, overrides=overrides)
    assert execute_calls == ['\nprint(1)']
    assert state['status'] == 'completed' and runtime.all_completed()
    assert '<TaskProgress>' not in output and '系统验收' in output
    assert any(event['event'] == 'task_execution_evidence' for event in events)


def test_duplicate_tree_does_not_discard_progress_for_confirmed_plan(tmp_path):
    runtime, plan = _tracked_runtime(tmp_path)
    response = '<TaskProgress>{"action":"start","task_id":"t"}</TaskProgress>'
    response += '<TaskTree>' + json.dumps(plan) + '</TaskTree>'
    state, _, _ = replay('interactive', [response, '<Answer>部分完成</Answer>'] * 2,
                          selected=True, overrides={'task_runtime': runtime})
    assert runtime.ledger['tasks'][0]['status'] == 'in_progress'
    assert state['status'] == 'warning'


def test_rejected_progress_is_retained_in_next_model_request(tmp_path):
    runtime, _ = _tracked_runtime(tmp_path)
    requests = []
    rejected = '<TaskProgress>{"action":"complete","task_id":"t"}</TaskProgress>'
    replay('interactive', [rejected] * 4, selected=True, overrides={
        'task_runtime': runtime,
        '_normalize_messages_for_llm_request': lambda messages: requests.append(list(messages)) or messages,
    })
    following = requests[1]
    assert {'role': 'assistant', 'content': rejected} in following
    assert following[-2]['role'] == 'user'


def test_attribution_rejections_share_bounded_recovery_budget(tmp_path):
    runtime, _ = _tracked_runtime(tmp_path)
    replies = ['<TaskProgress>{"action":"invalid"}</TaskProgress>', '<Code>print(1)</Code>'] * 2
    state, _, _ = replay('interactive', replies, selected=True, overrides={'task_runtime': runtime})
    assert state['rounds'] == 4 and state['status'] == 'warning'
    assert runtime.protocol_errors == 4


def test_separated_protocol_errors_do_not_abort_recovered_real_execution(tmp_path):
    import os
    runtime, _ = _tracked_runtime(tmp_path)
    workspace = tmp_path / 'work'
    (workspace / 'generated').mkdir(parents=True)
    output_file = workspace / 'result.csv'
    calls = []

    def execute(code, directory):
        calls.append(code)
        output_file.write_text('id\n' + str(len(calls)) + '\n')
        return '清单已保存'

    def snapshot(_):
        return {output_file: (output_file.stat().st_size, output_file.stat().st_mtime_ns)} if output_file.exists() else {}

    code = '<Code>print(1)</Code>'
    error = '<TaskProgress>{"action":"unknown","task_id":"t"}</TaskProgress>'
    replies = ['<TaskProgress>{"action":"start","task_id":"t"}</TaskProgress>' + code]
    replies += [error, code] * 4
    replies += ['<TaskProgress>{"action":"complete","task_id":"t","requirement_results":'
                '[{"requirement_id":"r","evidence_ids":["e5"],"conclusion":"实际清单"}]}'
                '</TaskProgress><Answer>分析完成</Answer>']
    overrides = dict(task_runtime=runtime, MAX_AGENT_ROUNDS=20, active_sources=[], Chinese_matplot_str='',
        _extract_executable_blocks=lambda _: [{'code': 'print(1)', 'language': 'python'}],
        _rewrite_file_paths=lambda code, _, **kwargs: code, normalize_artifact_literals=lambda code, _: code,
        _truncate_history_text=lambda text, _: text, _collect_workspace_file_state=snapshot,
        execute_code_safe=execute, run_with_progress=lambda operation: iter([('result', operation())]),
        detect_and_record_error=lambda *_: {}, _promote_pending_error_after_success=lambda *_: None,
        trim_text_for_budget=lambda text, **_: text, os=os, initial_workspace=set(), workspace=[],
        WORKSPACE_DIR=str(workspace), GENERATED_DIR=str(workspace / 'generated'), username='alice',
        build_download_url=lambda path: '/files/' + path, shutil=shutil, uniquify_path=lambda path: path)
    state, _, events = replay('interactive', replies, selected=True, overrides=overrides)
    assert len(calls) == 5 and state['status'] == 'completed'
    assert runtime.all_completed() and runtime.protocol_errors == 0
    assert sum(event['event'] == 'task_progress_rejected' for event in events) == 4


def test_repeated_tree_before_code_still_displays_and_executes_following_chunks(tmp_path):
    import os
    runtime, plan = _tracked_runtime(tmp_path)
    workspace = tmp_path / 'work'
    (workspace / 'generated').mkdir(parents=True)
    output_file = workspace / 'result.csv'
    executed = []

    def chunk(text):
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason=None,
                               delta=SimpleNamespace(content=text))])

    replies = [[chunk('<TaskTree>' + json.dumps(plan)), chunk('</TaskTree>'),
                chunk('<TaskProgress>{"action":"start","task_id":"t"}</TaskProgress>'),
                chunk('<Analyze>继续执行</Analyze><Code>print(1)</Code>')],
              '<TaskProgress>{"action":"complete","task_id":"t","requirement_results":'
              '[{"requirement_id":"r","evidence_ids":["e1"],"conclusion":"实际清单"}]}'
              '</TaskProgress><Answer>分析完成</Answer>']

    def execute(code, directory):
        executed.append(code)
        output_file.write_text('id\n001\n')
        return '实际清单已保存'

    def snapshot(_):
        return {output_file: (output_file.stat().st_size, 1)} if output_file.exists() else {}

    overrides = dict(task_runtime=runtime, active_sources=[], Chinese_matplot_str='',
        _extract_executable_blocks=lambda _: [{'code': 'print(1)', 'language': 'python'}],
        _rewrite_file_paths=lambda code, _, **kwargs: code, normalize_artifact_literals=lambda code, _: code,
        _truncate_history_text=lambda text, _: text, _collect_workspace_file_state=snapshot,
        execute_code_safe=execute, run_with_progress=lambda operation: iter([('result', operation())]),
        detect_and_record_error=lambda *_: {}, _promote_pending_error_after_success=lambda *_: None,
        trim_text_for_budget=lambda text, **_: text, os=os, initial_workspace=set(), workspace=[],
        WORKSPACE_DIR=str(workspace), GENERATED_DIR=str(workspace / 'generated'), username='alice',
        build_download_url=lambda path: '/files/' + path, shutil=shutil, uniquify_path=lambda path: path)
    state, output, _ = replay('interactive', replies, selected=True, overrides=overrides)
    assert len(executed) == 1 and 'print(1)' in executed[0]
    assert '<Analyze>继续执行</Analyze><Code>print(1)</Code>' in output
    assert '<TaskTree>' not in output and '<TaskProgress>' not in output
    assert state['status'] == 'completed' and runtime.all_completed()


def test_unexpanded_custom_task_cannot_execute_code_in_real_loop(tmp_path):
    from analysis_task_runtime import AnalysisTaskRuntime
    from task_execution import TaskExecutionStore
    runtime = AnalysisTaskRuntime(TaskExecutionStore(tmp_path / 'configs'), 'alice', 's',
        'run', tmp_path / 'work', plan={'tasks': [{'id': 'custom-1', 'name': '保留完整自定义要求'}]})
    reply = '<TaskProgress>{"action":"start","task_id":"custom-1"}</TaskProgress><Code>print(1)</Code>'
    state, _, _ = replay('interactive', [reply] * 4, selected=True, overrides={
        'task_runtime': runtime,
        '_extract_executable_blocks': lambda _: pytest.fail('unexpanded task executed code'),
    })
    assert state['status'] == 'warning' and state['rounds'] == 4
    assert runtime.ledger['tasks'][0]['status'] == 'pending'
    assert runtime.ledger['evidence'] == []
