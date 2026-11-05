"""Completed tasks can be corrected without reusing invalidated acceptance evidence."""
from copy import deepcopy
import json

import pytest

import task_execution as tasks
from analysis_task_runtime import AnalysisTaskRuntime


def _plan(grouped=False):
    leaves = [{'id': identifier, 'name': identifier, 'requirements': [{
        'id': 'list', 'text': '带主键与日期的完整清单', 'kind': 'artifact',
        'columns': ['id', 'date'], 'min_rows': 1,
    }]} for identifier in ('target', 'other')]
    return {'tasks': [{'id': 'group', 'name': '分组', 'children': leaves}] if grouped else leaves}


def _completed(tmp_path, grouped=False):
    ledger = tasks.create_ledger(_plan(grouped), 'run')
    artifact = tmp_path / 'list.csv'
    artifact.write_text('id,date\n001,2026-10-22\n')
    checked = tasks.inspect_artifact(tmp_path, artifact)
    for identifier in ('target', 'other'):
        ledger = tasks.start_task(ledger, identifier, run_id='run')
        ledger = tasks.record_execution(ledger, identifier, run_id='run', round_index=1,
            block_index=1, language='python', success=True, artifacts=[checked])
        ledger = tasks.complete_task(ledger, identifier, [{
            'requirement_id': 'list', 'evidence_ids': [ledger['evidence'][-1]['id']],
            'conclusion': '原执行已生成清单，后续发现需要纠正筛选边界',
        }], run_id='run')
    return ledger, checked


def _reopen(ledger, task_id='target', reason='纠正严格大于筛选条件', run_id='run'):
    return tasks.reopen_task(ledger, task_id, reason=reason, run_id=run_id)


def test_reopen_preserves_original_contracts_and_other_tasks_immutably(tmp_path):
    ledger, _ = _completed(tmp_path)
    previous = deepcopy(ledger)
    reopened = _reopen(ledger)
    target = reopened['tasks'][0]
    assert ledger == previous
    assert reopened['original_plan'] == ledger['original_plan']
    assert target['requirements'] == ledger['tasks'][0]['requirements']
    assert target['conclusions'] == ledger['tasks'][0]['conclusions']
    assert target['status'] == 'awaiting_review' and not target['acceptance_verified']
    assert target['reason'] == '纠正严格大于筛选条件'
    assert reopened['tasks'][1] == ledger['tasks'][1]
    assert reopened['evidence'][0]['stale'] is True
    assert reopened['evidence'][1] == ledger['evidence'][1]
    assert reopened['events'][-1]['kind'] == 'task_reopened'


def test_reopen_invalidates_every_old_target_evidence_including_review_and_failure(tmp_path):
    ledger, checked = _completed(tmp_path)
    ledger = {**ledger, 'evidence': [*ledger['evidence'],
        {**ledger['evidence'][0], 'id': 'e3', 'success': False},
        {'id': 'e4', 'kind': 'review', 'task_id': 'target', 'run_id': 'run',
         'success': True, 'evidence_ids': ['e1'], 'check': 'equal_period_days'},
    ]}
    reopened = _reopen(ledger)
    assert all(item['stale'] for item in reopened['evidence'] if item['task_id'] == 'target')
    assert next(item for item in reopened['evidence'] if item['task_id'] == 'other') == ledger['evidence'][1]


def test_reopened_task_requires_new_successful_execution_before_acceptance(tmp_path):
    ledger, checked = _completed(tmp_path)
    reopened = _reopen(ledger)
    old_conclusions = deepcopy(ledger['tasks'][0]['conclusions'])
    with pytest.raises(tasks.LedgerError):
        tasks.complete_task(reopened, 'target', old_conclusions, run_id='run')
    failed = tasks.record_execution(reopened, 'target', run_id='run', round_index=2,
        block_index=1, language='python', success=False)
    with pytest.raises(tasks.LedgerError):
        tasks.complete_task(failed, 'target', [{'requirement_id': 'list',
            'evidence_ids': ['e3'], 'conclusion': '失败执行不能验收'}], run_id='run')
    fresh = tasks.record_execution(failed, 'target', run_id='run', round_index=3,
        block_index=1, language='python', success=True, artifacts=[checked])
    with pytest.raises(tasks.LedgerError):
        tasks.complete_task(fresh, 'target', [{'requirement_id': 'list',
            'evidence_ids': ['e1', 'e4'], 'conclusion': '混入旧证据也应拒绝'}], run_id='run')
    accepted = tasks.complete_task(fresh, 'target', [{'requirement_id': 'list',
        'evidence_ids': ['e4'], 'conclusion': '仅使用新实际执行证据'}], run_id='run')
    assert accepted['tasks'][0]['acceptance_verified']
    event = next(item for item in accepted['events'] if item['kind'] == 'task_reopened')
    assert event['details']['previous_conclusions'] == old_conclusions
    assert event['details']['invalidated_evidence_ids'] == ['e1']


@pytest.mark.parametrize('status', ['pending', 'in_progress', 'awaiting_review', 'blocked', 'skipped'])
def test_reopen_rejects_every_noncompleted_state(tmp_path, status):
    ledger, _ = _completed(tmp_path)
    altered = {**ledger, 'tasks': [{**task, 'status': status} if task['id'] == 'target'
                                 else task for task in ledger['tasks']]}
    previous = deepcopy(altered)
    with pytest.raises(tasks.LedgerError):
        _reopen(altered)
    assert altered == previous


@pytest.mark.parametrize('reason', ['', ' ', None, 1])
def test_reopen_requires_a_nonempty_reason(tmp_path, reason):
    ledger, _ = _completed(tmp_path)
    with pytest.raises(tasks.LedgerError):
        _reopen(ledger, reason=reason)


def test_reopen_rejects_unknown_group_stopped_and_late_run(tmp_path):
    ledger, _ = _completed(tmp_path, grouped=True)
    for task_id in ('missing', 'group'):
        with pytest.raises(tasks.LedgerError):
            _reopen(ledger, task_id)
    with pytest.raises(tasks.LedgerError):
        _reopen(ledger, run_id='old-run')
    for status in ('completed', 'partial', 'cancelled'):
        with pytest.raises(tasks.LedgerError):
            _reopen({**ledger, 'run_status': status})


def test_reopen_rolls_parent_acceptance_back_without_changing_sibling(tmp_path):
    ledger, _ = _completed(tmp_path, grouped=True)
    reopened = _reopen(ledger)
    assert reopened['tasks'][0]['status'] == 'awaiting_review'
    assert not reopened['tasks'][0]['acceptance_verified']
    assert reopened['tasks'][2] == ledger['tasks'][2]


def test_current_resume_can_reopen_preserved_completed_task_but_old_run_cannot(tmp_path):
    ledger, _ = _completed(tmp_path)
    resumed = tasks.resume_ledger(ledger, 'new-run')
    with pytest.raises(tasks.LedgerError):
        _reopen(resumed, run_id='run')
    reopened = _reopen(resumed, run_id='new-run')
    assert reopened['active_run_id'] == 'new-run'
    assert reopened['tasks'][0]['status'] == 'awaiting_review'
    assert reopened['evidence'][0]['run_id'] == 'run'
    assert reopened['evidence'][0]['stale'] is True


@pytest.mark.parametrize('status', ['in_progress', 'awaiting_review'])
def test_reopen_cannot_steal_execution_from_another_active_leaf(tmp_path, status):
    ledger, _ = _completed(tmp_path)
    active = {**ledger, 'tasks': [{**task, 'status': status} if task['id'] == 'other'
                                else task for task in ledger['tasks']]}
    previous = deepcopy(active)
    with pytest.raises(tasks.LedgerError):
        _reopen(active)
    assert active == previous
    assert active['tasks'][0]['status'] == 'completed'
    assert not active['evidence'][0].get('stale', False)


def test_reopen_cannot_bypass_an_unfinished_preceding_task(tmp_path):
    ledger, _ = _completed(tmp_path)
    pending = {**ledger, 'tasks': [{**task, 'status': 'pending'} if task['id'] == 'target'
                                 else task for task in ledger['tasks']]}
    previous = deepcopy(pending)
    with pytest.raises(tasks.LedgerError):
        _reopen(pending, task_id='other')
    assert pending == previous


@pytest.mark.parametrize('status', ['completed', 'blocked', 'skipped'])
def test_reopen_remains_available_after_preceding_task_is_terminal(tmp_path, status):
    ledger, _ = _completed(tmp_path)
    terminal = {**ledger, 'tasks': [{**task, 'status': status} if task['id'] == 'target'
                                  else task for task in ledger['tasks']]}
    reopened = _reopen(terminal, task_id='other')
    assert reopened['tasks'][1]['status'] == 'awaiting_review'
    assert reopened['tasks'][0] == terminal['tasks'][0]


def test_runtime_reopen_demands_new_original_task_execution_and_acceptance(tmp_path):
    runtime = AnalysisTaskRuntime(tasks.TaskExecutionStore(tmp_path / 'configs'), 'alice', 's',
        'run', tmp_path, plan={'tasks': [_plan()['tasks'][0]]})
    progress = lambda action, **fields: '<TaskProgress>' + json.dumps({
        'action': action, 'task_id': 'target', **fields}) + '</TaskProgress>'
    assert not runtime.apply_progress(progress('start'))
    artifact = tmp_path / 'list.csv'
    artifact.write_text('id,date\n001,2026-10-22\n')
    old = runtime.record_execution('target', 1, 1, 'python', '初次清单', False, [artifact])
    result = lambda evidence: [{'requirement_id': 'list', 'evidence_ids': [evidence['id']],
                                'conclusion': '已核验完整清单'}]
    assert not runtime.apply_progress(progress('complete', requirement_results=result(old)))
    assert runtime.all_completed()
    assert not runtime.apply_progress(progress('reopen', reason='重核边界'))
    assert not runtime.all_completed()
    assert runtime.apply_progress(progress('complete', requirement_results=result(old)))
    assert runtime.execution_task() == 'target'
    artifact.write_text('id,date\n002,2026-10-22\n')
    new = runtime.record_execution('target', 2, 1, 'python', '纠正后的实际执行', False, [artifact])
    assert not runtime.apply_progress(progress('complete', requirement_results=result(new)))
    assert runtime.all_completed()
