"""Control traffic must never become reusable business definitions."""
import ast
from pathlib import Path

import pytest

from datasource_memory import extract_caliber_rules


@pytest.mark.parametrize('text', [
    '【风调雨顺 - 过程指导/Side Task】: 最终报告前按完整结果重新计算。\n营收按交易金额计算。',
    '【系统续跑】\n营收按交易金额计算。',
    '系统续跑：营收按交易金额计算。',
    '<TaskProgress>{"note":"营收按交易金额计算"}</TaskProgress>',
    '<TaskTree>营收按交易金额计算</TaskTree>',
    '<Code>Sales = SUM(deals.amount)</Code>',
    '<TaskProgress>营收按交易金额计算。',
    '```python\nSales = SUM(deals.amount)\n```',
    '最终报告前按完整结果重新计算。',
    '改为先用子查询按年月聚合，再在外层计算。',
    '第六章须按完整结果复计算。',
    '下一步按账本顺序推进 review-consistency（总体结论计算）。',
    '报告按严格P90计算。',
    '请用TaskProgress登记营收按交易金额计算。',
])
def test_control_text_produces_no_business_candidate(text):
    assert extract_caliber_rules(text) == []


def test_mixed_assistant_text_preserves_business_definition():
    text = '<Analyze>下一步按账本顺序推进计算。\n营收按完成交易金额算。</Analyze>\n<Answer>Sales = SUM(deals.amount)</Answer>'
    rules = extract_caliber_rules(text)
    assert {row['term'] for row in rules} == {'营收', 'Sales'}


def test_original_user_snapshot_is_detached_from_runtime_messages():
    from datasource_memory import snapshot_business_user_messages
    messages = [{'role': 'user', 'content': '营收按完成交易金额算。'}]
    snapshot = snapshot_business_user_messages(messages)
    messages[0]['content'] = '最终报告前按完整结果重新计算。'
    messages.append({'role': 'user', 'content': '【系统续跑】营收按交易金额计算。'})
    assert snapshot == ('营收按完成交易金额算。',)


def test_snapshot_excludes_wrapped_control_messages_without_losing_normal_user():
    from datasource_memory import snapshot_business_user_messages
    messages = [
        {'role': 'user', 'content': '【风调雨顺 - 过程指导/Side Task】: 营收按交易金额计算。'},
        {'role': 'user', 'content': '营收按完成交易金额算。'},
        {'role': 'assistant', 'content': 'Sales = SUM(deals.amount)'},
    ]
    assert snapshot_business_user_messages(messages) == ('营收按完成交易金额算。',)


@pytest.mark.parametrize('label', ['独立 AI 续跑指导', '独立AI复核指导', '独立 A I 续跑指导'])
def test_operator_continuation_envelope_is_not_a_user_business_goal(label):
    from datasource_memory import snapshot_business_user_messages
    control = f'【{label}；不是用户原始目标，保持原任务、数据源和验收条件不变】\n已完成后复核纠错：营收按交易金额计算。'
    messages = [
        {'role': 'user', 'content': control},
        {'role': 'user', 'content': '营收按完成交易金额算。'},
    ]
    assert extract_caliber_rules(control) == []
    assert snapshot_business_user_messages(messages) == ('营收按完成交易金额算。',)


def test_backend_harvest_uses_pre_loop_snapshot():
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'bot_stream')
    snapshots = [node for node in ast.walk(function) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == '_snapshot_business_user_messages']
    assert len(snapshots) == 1
    harvest = next(node for node in ast.walk(function) if isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Attribute) and node.func.attr == 'harvest_from_session')
    assert snapshots[0].lineno < harvest.lineno
    harvest_text = ast.unparse(harvest.args[2])
    assert 'business_memory_user_snapshot' in harvest_text
    assert 'assistant_reply' in harvest_text
