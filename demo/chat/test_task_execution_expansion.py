"""Weak user-added tasks can gain bounded, evidence-based child tasks."""
from copy import deepcopy

import pytest

from task_execution import (
    LedgerError, cancel_ledger, complete_task, create_ledger, expand_task,
    inspect_artifact, ledger_summary, record_execution, start_task,
)


def weak_plan():
    return {'tasks': [{'id': 'group', 'name': '原分析', 'children': [
        {'id': 'custom-1', 'name': '广东省新企业的特征分析',
         'description': '保留用户追加目标并先分解'},
        {'id': 'later', 'name': '后续分析'},
    ]}]}


def child(task_id='features', requirements=None):
    return {'id': task_id, 'name': '新企业特征表', 'requirements': requirements or [
        {'id': task_id + '-table', 'text': '新企业特征表含企业及新企业标识',
         'kind': 'artifact', 'artifact_suffix': '.csv',
         'columns': ['企业名称', '新企业标识'], 'min_rows': 1},
    ]}


def expanded(ledger, children=None, **kwargs):
    return expand_task(ledger, 'custom-1', children if children is not None else [child()],
                       reason='将用户追加目标明确为可核验交付', run_id='run', **kwargs)


def test_weak_leaf_expansion_preserves_original_goal_and_snapshots():
    plan = weak_plan()
    ledger = create_ledger(plan, 'run')
    before, planned = deepcopy(ledger), deepcopy(plan)
    additions = [child()]
    result = expanded(ledger, additions)

    assert ledger == before
    assert plan == planned
    assert result['original_plan'] == planned
    assert result['tasks'][1] == {**before['tasks'][1], 'child_ids': ['features']}
    assert result['tasks'][2]['parent_id'] == 'custom-1'
    assert result['tasks'][2]['derived'] is True
    assert result['tasks'][2]['acceptance_detailed'] is True
    assert result['revision'] == before['revision'] + 1
    assert result['events'][-1]['kind'] == 'task_expanded'
    assert result['events'][-1]['task_id'] == 'custom-1'
    assert result['events'][-1]['details']['reason'] == '将用户追加目标明确为可核验交付'
    assert additions == [child()]


def test_expansion_keeps_depth_first_order_before_later_tasks():
    ledger = create_ledger(weak_plan(), 'run')
    children = [{'id': 'features', 'name': '分析细化', 'children': [
        child('counts'), child('amounts')]}, child('report')]
    result = expanded(ledger, children)

    assert [task['id'] for task in result['tasks']] == [
        'group', 'custom-1', 'features', 'counts', 'amounts', 'report', 'later']
    assert result['tasks'][1]['child_ids'] == ['features', 'report']
    assert result['tasks'][2]['child_ids'] == ['counts', 'amounts']
    assert ledger_summary(result)['total'] == 4
    with pytest.raises(LedgerError, match='前序'):
        start_task(result, 'later', run_id='run')


def test_new_children_drive_parent_status_and_verification(tmp_path):
    ledger = create_ledger({'tasks': [weak_plan()['tasks'][0]['children'][0]]}, 'run')
    ledger = expanded(ledger)
    ledger = start_task(ledger, 'features', run_id='run')
    assert ledger['tasks'][0]['status'] == 'in_progress'
    path = tmp_path / 'features.csv'
    path.write_text('企业名称,新企业标识\n企业甲,1\n', encoding='utf-8')
    ledger = record_execution(ledger, 'features', run_id='run', round_index=1,
                              block_index=1, language='python', success=True,
                              artifacts=[inspect_artifact(tmp_path, path)])
    ledger = complete_task(ledger, 'features', [{'requirement_id': 'features-table',
        'evidence_ids': ['e1'], 'conclusion': '字段与非空记录已检查'}], run_id='run')
    assert ledger['tasks'][0]['status'] == 'completed'
    assert ledger['tasks'][0]['acceptance_verified'] is True
    assert ledger_summary(ledger)['all_completed'] is True


@pytest.mark.parametrize('status', ['in_progress', 'awaiting_review', 'completed', 'blocked', 'skipped'])
def test_only_pending_leaves_can_be_expanded(status):
    ledger = create_ledger(weak_plan(), 'run')
    ledger = {**ledger, 'tasks': [{**task, 'status': status}
                                if task['id'] == 'custom-1' else task for task in ledger['tasks']]}
    with pytest.raises(LedgerError, match='待开始'):
        expanded(ledger)


def test_explicit_requirements_cannot_be_replaced_even_if_only_execution():
    original = weak_plan()['tasks'][0]['children'][0]
    ledger = create_ledger({'tasks': [{**original, 'requirements': [
        {'text': '用户指定的步骤', 'kind': 'execution'}]}]}, 'run')
    with pytest.raises(LedgerError, match='明确验收'):
        expanded(ledger)


def test_groups_and_existing_expansions_cannot_be_replaced():
    ledger = expanded(create_ledger(weak_plan(), 'run'))
    with pytest.raises(LedgerError):
        expanded(ledger, [child('replacement')])
    with pytest.raises(LedgerError):
        expand_task(ledger, 'group', [child('replacement')], reason='重新分组', run_id='run')


@pytest.mark.parametrize('evidence', [
    {'id': 'e1', 'task_id': 'custom-1', 'success': True},
    {'id': 'e1', 'task_id': 'custom-1', 'success': False},
    {'id': 'e1', 'task_id': 'custom-1', 'success': True, 'stale': True},
])
def test_tasks_with_any_prior_evidence_cannot_be_rewritten(evidence):
    ledger = create_ledger(weak_plan(), 'run')
    ledger = {**ledger, 'evidence': [evidence]}
    with pytest.raises(LedgerError, match='证据或结论'):
        expanded(ledger)


def test_tasks_with_prior_conclusions_cannot_be_rewritten():
    ledger = create_ledger(weak_plan(), 'run')
    ledger = {**ledger, 'tasks': [{**task, 'conclusions': [{'conclusion': '旧结论'}]}
                                if task['id'] == 'custom-1' else task for task in ledger['tasks']]}
    with pytest.raises(LedgerError, match='证据或结论'):
        expanded(ledger)


@pytest.mark.parametrize('requirements', [
    None,
    [{'text': '执行即可', 'kind': 'execution'}],
    [{'text': '任意CSV', 'kind': 'artifact', 'artifact_suffix': '.csv'}],
    [{'text': '只有列名', 'kind': 'artifact', 'columns': ['企业名称']}],
    [{'text': '任意TXT', 'kind': 'artifact', 'artifact_suffix': '.txt'}],
    [{'text': '无法检查', 'kind': 'review', 'review_check': 'model_claim'}],
    [{'text': '空列检查', 'kind': 'review', 'review_check': 'equal_period_days', 'column': ' '}],
    [{'text': '错位列检查', 'kind': 'review', 'review_check': 'equal_period_days',
      'column': ' period_days'}],
    [{'text': '不支持的表', 'kind': 'artifact', 'artifact_suffix': '.xlsx',
      'columns': ['企业名称'], 'min_rows': 1}],
    [{'text': '非表格带明确数量', 'kind': 'artifact', 'artifact_suffix': '.md', 'min_rows': 2}],
    [{'text': '报告', 'kind': 'artifact', 'artifact_suffix': '.md'},
     {'text': '执行声明', 'kind': 'execution'}],
])
def test_each_new_leaf_requires_only_supported_strong_acceptance(requirements):
    new_child = {'id': 'features', 'name': '分析细化'}
    if requirements is not None:
        new_child = {**new_child, 'requirements': requirements}
    with pytest.raises(LedgerError, match='强验收'):
        expanded(create_ledger(weak_plan(), 'run'), [new_child])


@pytest.mark.parametrize('requirement', [
    {'text': '可为空的结构表', 'kind': 'artifact', 'artifact_suffix': '.parquet',
     'columns': ['企业名称'], 'allow_empty': True},
    {'text': '任意已支持表格式', 'kind': 'artifact', 'columns': ['企业名称'], 'min_rows': 1},
    {'text': '报告', 'kind': 'artifact', 'artifact_suffix': '.md'},
    {'text': '报告', 'kind': 'artifact', 'artifact_suffix': '.markdown'},
    {'text': 'PDF', 'kind': 'artifact', 'artifact_suffix': '.pdf'},
    {'text': '同天数检查', 'kind': 'review', 'review_check': 'equal_period_days'},
])
def test_supported_strong_artifact_and_server_review_conditions_are_accepted(requirement):
    result = expanded(create_ledger(weak_plan(), 'run'), [child(requirements=[requirement])])
    assert result['tasks'][2]['acceptance_detailed'] is True


@pytest.mark.parametrize('children', [[], {}, {'tasks': [child()]}, None,
                                      [child('later')], [child(), child()]])
def test_empty_malformed_or_duplicate_children_are_rejected(children):
    ledger = create_ledger(weak_plan(), 'run')
    with pytest.raises(LedgerError):
        expand_task(ledger, 'custom-1', children, reason='细化', run_id='run')


def test_total_task_count_is_bounded_across_existing_and_new_nodes():
    ledger = create_ledger({'tasks': [{'id': 'custom-1', 'name': '细化目标'},
        *[{'id': f'old-{index}', 'name': '既有任务'} for index in range(198)]]}, 'run')
    assert len(expanded(ledger)['tasks']) == 200
    with pytest.raises(LedgerError, match='超限'):
        expanded(ledger, [child('first'), child('second')])


def chain(depth):
    node = {'id': 'custom-1', 'name': '末层目标'}
    for index in range(depth):
        node = {'id': f'ancestor-{index}', 'name': '分组', 'children': [node]}
    return {'tasks': [node]}


def test_depth_limit_counts_existing_ancestors_and_new_descendants():
    allowed = expanded(create_ledger(chain(10), 'run'))
    assert allowed['tasks'][-1]['id'] == 'features'
    with pytest.raises(LedgerError, match='层级'):
        expanded(create_ledger(chain(11), 'run'))
    with pytest.raises(LedgerError, match='层级'):
        expanded(create_ledger(chain(10), 'run'), [
            {'id': 'new-group', 'name': '细化分组', 'children': [child()]}])


def test_stopped_and_replaced_runs_cannot_expand():
    ledger = create_ledger(weak_plan(), 'run')
    with pytest.raises(LedgerError, match='运行'):
        expanded(cancel_ledger(ledger, '用户停止', run_id='run'))
    with pytest.raises(LedgerError, match='运行'):
        expand_task(ledger, 'custom-1', [child()], reason='细化', run_id='old-run')


def test_expansion_requires_a_nonempty_reason():
    with pytest.raises(LedgerError, match='原因'):
        expand_task(create_ledger(weak_plan(), 'run'), 'custom-1', [child()], reason='', run_id='run')
