"""Replay real bot_stream control flow with deterministic model streams (no DB/model calls)."""
import ast
import json
import queue
import re
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from task_tree_protocol import TaskTreeStream, parse_task_tree, task_tree_action


def replay(mode, replies, selected=False):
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
    def complete(*_):
        text = next(responses)
        return iter([SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason=None,delta=SimpleNamespace(content=text))]), SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',delta=SimpleNamespace(content=None))])])
    env = dict(globals(), MAX_AGENT_ROUNDS=5, MAX_EMPTY_LLM_ROUNDS=2,
        messages=[{'role':'user','content':'用户选择了以下分析任务：1' if selected else '分析分布'}],
        analysis_mode=mode, analysis_history_settings={}, session_id='test', WORKSPACE_DIR='/tmp',
        history_recorder=SimpleNamespace(log=lambda **kw:events.append(kw)),
        SESSION_GUIDANCE={}, llm_model='stub', llm_client=None,runtime_provider={},effective_temperature=0,
        _normalize_messages_for_llm_request=lambda x:x, _provider_supports_vllm_controls=lambda _:False,
        _sanitize_model_provider_for_history=lambda _: {}, _create_chat_completion_with_retry=complete,
        _has_user_task_selection=lambda _:selected, time_module=time)
    exec(compile(module, '<actual bot_stream loop>', 'exec'),env)
    output = list(env['run']())
    return output[-1], ''.join(output[:-1]), events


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
