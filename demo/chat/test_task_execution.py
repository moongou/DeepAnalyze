"""Task acceptance must follow server evidence, never completion claims."""
from copy import deepcopy
from pathlib import Path

import pytest

from task_execution import (
    LedgerError, TaskExecutionStore, add_derived_task, cancel_ledger,
    complete_task, create_ledger, inspect_artifact, ledger_summary,
    record_execution, record_review, resume_ledger, review_equal_period_days,
    set_task_status, start_task,
)


def plan():
    return {'tasks': [{'id': '5', 'name': '风险分析', 'children': [
        {'id': '5.1', 'name': '评分', 'description': '计算省级评分'},
        {'id': '5.2', 'name': '重点清单', 'description': '企业与报关单双清单',
         'requirements': [
             {'id': 'enterprises', 'text': '企业清单', 'kind': 'artifact',
              'artifact_suffix': '.csv', 'columns': ['企业名称'], 'min_rows': 1},
             {'id': 'declarations', 'text': '报关单清单', 'kind': 'artifact',
              'artifact_suffix': '.csv', 'columns': ['报关单号'], 'min_rows': 1},
         ]},
    ]}]}


def executed_first(ledger):
    ledger = start_task(ledger, '5.1', run_id='run-1')
    ledger = record_execution(ledger, '5.1', run_id='run-1', round_index=1,
                              block_index=1, language='python', success=True,
                              summary='评分已计算')
    return complete_task(ledger, '5.1', [
        {'requirement_id': '5.1-r1', 'evidence_ids': ['e1'], 'conclusion': '评分已形成'},
    ], run_id='run-1')


def csv_artifact(tmp_path, name, columns):
    path = tmp_path / name
    path.write_text(','.join(columns) + '\n' + ','.join('001' for _ in columns), encoding='utf-8')
    return inspect_artifact(tmp_path, path)


def test_creation_preserves_input_and_defaults_requirements():
    original = plan()
    before = deepcopy(original)
    ledger = create_ledger(original, 'run-1')
    assert original == before
    assert ledger['tasks'][1]['requirements'][0]['text'] == '计算省级评分'
    assert ledger['tasks'][1]['status'] == 'pending'
    assert ledger_summary(ledger)['completed'] == 0


def test_explicit_acceptance_is_distinguished_from_description_fallback():
    ledger = create_ledger(plan(), 'run-1')
    by_id = {task['id']: task for task in ledger['tasks']}
    assert by_id['5.1']['acceptance_detailed'] is False
    assert by_id['5.2']['acceptance_detailed'] is True
    assert by_id['5']['acceptance_detailed'] is False
    basic_completed = executed_first(ledger)
    assert basic_completed['tasks'][1]['status'] == 'completed'
    assert basic_completed['tasks'][1]['acceptance_detailed'] is False


def test_execution_and_completion_never_mutate_old_snapshots():
    ledger = create_ledger(plan(), 'run-1')
    before = deepcopy(ledger)
    completed = executed_first(ledger)
    assert ledger == before
    assert completed['tasks'][1]['status'] == 'completed'
    assert completed['evidence'][0]['run_id'] == 'run-1'
    assert completed['evidence'][0]['round_index'] == 1


def test_order_and_single_active_task_are_enforced():
    ledger = create_ledger(plan(), 'run-1')
    with pytest.raises(LedgerError, match='前序'):
        start_task(ledger, '5.2', run_id='run-1')
    ledger = start_task(ledger, '5.1', run_id='run-1')
    with pytest.raises(LedgerError):
        start_task(ledger, '5.2', run_id='run-1')


def test_successful_execution_is_not_automatic_completion():
    ledger = start_task(create_ledger(plan(), 'run-1'), '5.1', run_id='run-1')
    ledger = record_execution(ledger, '5.1', run_id='run-1', round_index=1,
                              block_index=1, language='sql', success=True)
    assert ledger['tasks'][1]['status'] == 'awaiting_review'
    with pytest.raises(LedgerError, match='验收'):
        complete_task(ledger, '5.1', [], run_id='run-1')


def test_failed_execution_cannot_be_used_to_complete():
    ledger = start_task(create_ledger(plan(), 'run-1'), '5.1', run_id='run-1')
    ledger = record_execution(ledger, '5.1', run_id='run-1', round_index=1,
                              block_index=1, language='python', success=False, error='代码执行失败')
    with pytest.raises(LedgerError, match='成功证据'):
        complete_task(ledger, '5.1', [{'requirement_id': '5.1-r1',
            'evidence_ids': ['e1'], 'conclusion': '已经完成'}], run_id='run-1')


def test_session_1792510612692_missing_declaration_list_does_not_complete_5_2(tmp_path):
    ledger = start_task(executed_first(create_ledger(plan(), 'run-1')), '5.2', run_id='run-1')
    enterprise = csv_artifact(tmp_path, 'enterprise.csv', ['企业名称', '风险评分'])
    ledger = record_execution(ledger, '5.2', run_id='run-1', round_index=41,
                              block_index=1, language='python', success=True, artifacts=[enterprise])
    claims = [
        {'requirement_id': 'enterprises', 'evidence_ids': ['e2'], 'conclusion': '企业清单已导出'},
        {'requirement_id': 'declarations', 'evidence_ids': ['e2'], 'conclusion': '报关单清单已导出'},
    ]
    with pytest.raises(LedgerError, match='报关单清单'):
        complete_task(ledger, '5.2', claims, run_id='run-1')
    assert ledger['tasks'][2]['status'] == 'awaiting_review'
    assert ledger_summary(ledger)['completed'] == 1


def test_both_artifacts_allow_completion_and_parent_rollup(tmp_path):
    ledger = start_task(executed_first(create_ledger(plan(), 'run-1')), '5.2', run_id='run-1')
    artifacts = [csv_artifact(tmp_path, 'enterprise.csv', ['企业名称']),
                 csv_artifact(tmp_path, 'declaration.csv', ['报关单号'])]
    ledger = record_execution(ledger, '5.2', run_id='run-1', round_index=42,
                              block_index=1, language='python', success=True, artifacts=artifacts)
    ledger = complete_task(ledger, '5.2', [
        {'requirement_id': item, 'evidence_ids': ['e2'], 'conclusion': '已核对文件与字段'}
        for item in ('enterprises', 'declarations')
    ], run_id='run-1')
    assert ledger['tasks'][0]['status'] == 'completed'
    assert ledger['tasks'][2]['acceptance_verified'] is True
    assert ledger['tasks'][1]['acceptance_verified'] is False
    assert ledger_summary(ledger)['all_completed'] is False


def test_reviews_need_independently_recorded_server_check():
    value = {'tasks': [{'id': 'time', 'name': '时间比较', 'requirements': [
        {'id': 'comparable', 'text': '比较窗口可比', 'kind': 'review', 'review_check': 'time_window_comparable'}]}]}
    ledger = start_task(create_ledger(value, 'run-1'), 'time', run_id='run-1')
    ledger = record_execution(ledger, 'time', run_id='run-1', round_index=1,
                              block_index=1, language='python', success=True)
    claim = [{'requirement_id': 'comparable', 'evidence_ids': ['e1'], 'conclusion': '可比'}]
    with pytest.raises(LedgerError, match='比较窗口可比'):
        complete_task(ledger, 'time', claim, run_id='run-1')
    ledger = record_review(ledger, 'time', run_id='run-1', check='time_window_comparable',
                           passed=True, evidence_ids=['e1'], summary='同天数窗口已经核对')
    ledger = complete_task(ledger, 'time', [{**claim[0], 'evidence_ids': ['e2']}], run_id='run-1')
    assert ledger_summary(ledger)['all_completed']


def test_blocked_and_skipped_need_reason_and_are_never_counted_completed():
    ledger = create_ledger(plan(), 'run-1')
    with pytest.raises(LedgerError, match='原因'):
        set_task_status(ledger, '5.1', 'blocked', '', run_id='run-1')
    ledger = set_task_status(ledger, '5.1', 'blocked', '数据不可用', run_id='run-1')
    ledger = start_task(ledger, '5.2', run_id='run-1')
    ledger = set_task_status(ledger, '5.2', 'skipped', '用户调整范围', run_id='run-1')
    summary = ledger_summary(ledger)
    assert summary['completed'] == 0
    assert summary['blocked'] == 1
    assert summary['skipped'] == 1
    assert not summary['all_completed']


def test_derived_task_is_tracked_without_overwriting_original_plan():
    ledger = create_ledger(plan(), 'run-1')
    original = deepcopy(ledger['original_plan'])
    derived = add_derived_task(ledger, {'id': '5.3', 'name': '口径修正', 'description': '核查金额单位'},
                               parent_id='5', reason='实测单位有歧义', run_id='run-1')
    assert derived['original_plan'] == original
    assert derived['tasks'][-1]['derived']
    assert len(ledger['tasks']) == 3


def test_cancel_resume_isolates_late_results():
    ledger = start_task(create_ledger(plan(), 'run-1'), '5.1', run_id='run-1')
    cancelled = cancel_ledger(ledger, '用户停止', run_id='run-1')
    with pytest.raises(LedgerError, match='运行'):
        record_execution(cancelled, '5.1', run_id='run-1', round_index=1,
                          block_index=1, language='python', success=True)
    resumed = resume_ledger(cancelled, 'run-2')
    with pytest.raises(LedgerError, match='运行'):
        start_task(resumed, '5.1', run_id='run-1')
    assert resumed['tasks'][1]['status'] == 'pending'
    assert resumed['run_history'] == ['run-1', 'run-2']


@pytest.mark.parametrize('owner,session', [('../bad', 'session'), ('alice', '../session'), ('alice', '/tmp/x')])
def test_store_rejects_path_traversal(tmp_path, owner, session):
    store = TaskExecutionStore(tmp_path)
    with pytest.raises(LedgerError):
        store.create(owner, session, plan(), 'run-1')


def test_store_is_account_scoped_atomic_and_returns_detached_snapshots(tmp_path):
    store = TaskExecutionStore(tmp_path)
    original = store.create('alice', 'session-1', plan(), 'run-1')
    assert store.load('bob', 'session-1') is None
    current = store.update('alice', 'session-1', 'run-1',
                           lambda value: start_task(value, '5.1', run_id='run-1'))
    assert original['tasks'][1]['status'] == 'pending'
    assert store.load('alice', 'session-1') == current
    assert (tmp_path / 'alice' / 'task_execution' / 'session-1.json').is_file()
    assert list((tmp_path / 'alice' / 'task_execution').glob('*.tmp')) == []


def test_store_will_not_replace_existing_plan_or_accept_late_run(tmp_path):
    store = TaskExecutionStore(tmp_path)
    store.create('alice', 'session-1', plan(), 'run-1')
    with pytest.raises(LedgerError, match='已有'):
        store.create('alice', 'session-1', plan(), 'run-2')
    store.resume('alice', 'session-1', 'run-2')
    with pytest.raises(LedgerError, match='运行'):
        store.update('alice', 'session-1', 'run-1', lambda value: value)


def test_store_rejects_symlinked_account_or_session(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (tmp_path / 'alice').symlink_to(outside, target_is_directory=True)
    with pytest.raises(LedgerError):
        TaskExecutionStore(tmp_path).create('alice', 'session', plan(), 'run-1')


def test_artifact_inspection_rejects_missing_outside_and_symlinked_files(tmp_path):
    with pytest.raises(LedgerError):
        inspect_artifact(tmp_path, tmp_path / 'missing.csv')
    with pytest.raises(LedgerError):
        inspect_artifact(tmp_path, Path('/etc/hosts'))
    csv_artifact(tmp_path, 'real.csv', ['a'])
    link = tmp_path / 'linked.csv'
    link.symlink_to(tmp_path / 'real.csv')
    with pytest.raises(LedgerError):
        inspect_artifact(tmp_path, link)


@pytest.mark.parametrize('bad_plan', [
    {'tasks': []}, {'tasks': [{'name': 'missing id'}]},
    {'tasks': [{'id': 'x', 'name': 'a'}, {'id': 'x', 'name': 'b'}]},
    {'tasks': [{'id': 'x', 'name': 'a', 'requirements': [{'id': 'r', 'text': 'x', 'kind': 'unknown'}]}]},
    {'tasks': [{'id': 'x', 'name': 'a', 'requirements': [{'id': 'r', 'text': 'x', 'kind': 'artifact'}]}]},
])
def test_malformed_plans_are_rejected(bad_plan):
    with pytest.raises(LedgerError):
        create_ledger(bad_plan, 'run-1')


def test_legacy_untracked_never_implies_verified_completion():
    summary = ledger_summary(None)
    assert summary['tracking'] == 'legacy_untracked'
    assert summary['all_completed'] is False


@pytest.mark.parametrize('days,expected', [('30\n30', True), ('30\n25', False),
                                         ('30\n', False), ('0\n0', False),
                                         ('30\nunknown', False), ('30.5\n30.5', False)])
def test_period_comparison_review_checks_actual_csv_values(tmp_path, days, expected):
    value = {'tasks': [{'id': 'time', 'name': '趋势', 'requirements': [
        {'id': 'period', 'text': '完整月份同天数比较', 'kind': 'review',
         'review_check': 'equal_period_days', 'column': 'period_days'}]}]}
    ledger = start_task(create_ledger(value, 'run-1'), 'time', run_id='run-1')
    path = tmp_path / 'periods.csv'
    path.write_text('period_days\n' + days, encoding='utf-8')
    ledger = record_execution(ledger, 'time', run_id='run-1', round_index=1, block_index=1,
                              language='python', success=True, artifacts=[inspect_artifact(tmp_path, path)])
    reviewed = review_equal_period_days(ledger, 'time', run_id='run-1', workspace=tmp_path,
                                        evidence_ids=['e1'], column='period_days')
    assert reviewed['evidence'][-1]['success'] is expected
    result = [{'requirement_id': 'period', 'evidence_ids': ['e2'], 'conclusion': '同天数检查'}]
    if expected:
        assert complete_task(reviewed, 'time', result, run_id='run-1')['tasks'][0]['status'] == 'completed'
    else:
        with pytest.raises(LedgerError):
            complete_task(reviewed, 'time', result, run_id='run-1')


def test_review_refuses_artifact_that_changed_after_execution(tmp_path):
    value = {'tasks': [{'id': 't', 'name': 'trend'}]}
    ledger = start_task(create_ledger(value, 'run-1'), 't', run_id='run-1')
    path = tmp_path / 'period.csv'
    path.write_text('period_days\n30\n25', encoding='utf-8')
    ledger = record_execution(ledger, 't', run_id='run-1', round_index=1, block_index=1,
                              language='python', success=True, artifacts=[inspect_artifact(tmp_path, path)])
    path.write_text('period_days\n30\n30', encoding='utf-8')
    with pytest.raises(LedgerError, match='变化'):
        review_equal_period_days(ledger, 't', run_id='run-1', workspace=tmp_path, evidence_ids=['e1'])


def test_resume_invalidates_unaccepted_evidence_but_retains_completed_provenance():
    ledger = executed_first(create_ledger(plan(), 'run-1'))
    ledger = start_task(ledger, '5.2', run_id='run-1')
    ledger = record_execution(ledger, '5.2', run_id='run-1', round_index=2,
                              block_index=1, language='python', success=True)
    resumed = resume_ledger(ledger, 'run-2')
    assert resumed['evidence'][0].get('stale') is not True
    assert resumed['evidence'][1]['stale'] is True
    assert resumed['tasks'][1]['status'] == 'completed'
    assert resumed['tasks'][2]['status'] == 'pending'


def test_derived_task_is_inserted_with_its_parent_before_later_main_tasks():
    value = {'tasks': [*plan()['tasks'], {'id': '6', 'name': '报告'}]}
    ledger = create_ledger(value, 'run-1')
    ledger = add_derived_task(ledger, {'id': '5.3', 'name': '追加核验'},
                              parent_id='5', reason='样本核验', run_id='run-1')
    assert [task['id'] for task in ledger['tasks']] == ['5', '5.1', '5.2', '5.3', '6']


def test_duplicate_requirement_ids_and_missing_conclusions_are_rejected():
    ledger = start_task(create_ledger(plan(), 'run-1'), '5.1', run_id='run-1')
    ledger = record_execution(ledger, '5.1', run_id='run-1', round_index=1,
                              block_index=1, language='python', success=True)
    with pytest.raises(LedgerError):
        complete_task(ledger, '5.1', [{'requirement_id': 'wrong', 'evidence_ids': ['e1'], 'conclusion': 'x'}], run_id='run-1')
    with pytest.raises(LedgerError):
        complete_task(ledger, '5.1', [{'requirement_id': '5.1-r1', 'evidence_ids': ['e1'], 'conclusion': ''}], run_id='run-1')


def test_store_atomic_failure_preserves_previous_snapshot(tmp_path, monkeypatch):
    store = TaskExecutionStore(tmp_path)
    original = store.create('alice', 'session-1', plan(), 'run-1')
    def refuse_replace(source, target):
        raise OSError('simulated disk failure')
    monkeypatch.setattr('task_execution.store.os.replace', refuse_replace)
    with pytest.raises(OSError):
        store.update('alice', 'session-1', 'run-1',
                     lambda ledger: start_task(ledger, '5.1', run_id='run-1'))
    assert store.load('alice', 'session-1') == original
    assert list((tmp_path / 'alice' / 'task_execution').glob('*.tmp')) == []


def test_store_parallel_updates_do_not_lose_evidence(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    store = TaskExecutionStore(tmp_path)
    store.create('alice', 'session-1', plan(), 'run-1')
    store.update('alice', 'session-1', 'run-1', lambda ledger: start_task(ledger, '5.1', run_id='run-1'))
    def record(index):
        return store.update('alice', 'session-1', 'run-1', lambda ledger: record_execution(
            ledger, '5.1', run_id='run-1', round_index=index, block_index=1,
            language='python', success=True))
    with ThreadPoolExecutor(max_workers=4) as executor:
        assert len(list(executor.map(record, range(20)))) == 20
    ledger = store.load('alice', 'session-1')
    assert len(ledger['evidence']) == 20
    assert len({item['id'] for item in ledger['evidence']}) == 20


def test_parent_acceptance_requirements_are_not_silently_ignored():
    value = {'tasks': [{'id': 'parent', 'name': '报告', 'requirements': ['额外独立交付'],
                       'children': [{'id': 'leaf', 'name': '分析'}]}]}
    with pytest.raises(LedgerError, match='叶'):
        create_ledger(value, 'run-1')


def test_failed_then_retried_execution_only_uses_actual_success():
    ledger = start_task(create_ledger(plan(), 'run-1'), '5.1', run_id='run-1')
    ledger = record_execution(ledger, '5.1', run_id='run-1', round_index=1,
                              block_index=1, language='python', success=False, error='请求超时')
    ledger = record_execution(ledger, '5.1', run_id='run-1', round_index=2,
                              block_index=1, language='python', success=True)
    result = [{'requirement_id': '5.1-r1', 'evidence_ids': ['e2'], 'conclusion': '重试成功，已核对评分'}]
    assert complete_task(ledger, '5.1', result, run_id='run-1')['tasks'][1]['status'] == 'completed'


def test_review_is_bound_to_exact_column_not_just_check_name(tmp_path):
    value = {'tasks': [{'id': 't', 'name': 'trend', 'requirements': [
        {'id': 'period', 'text': '天数可比', 'kind': 'review',
         'review_check': 'equal_period_days', 'column': 'actual_days'}]}]}
    ledger = start_task(create_ledger(value, 'run-1'), 't', run_id='run-1')
    path = tmp_path / 'periods.csv'
    path.write_text('period_days,actual_days\n30,30\n30,25', encoding='utf-8')
    ledger = record_execution(ledger, 't', run_id='run-1', round_index=1, block_index=1,
                              language='python', success=True, artifacts=[inspect_artifact(tmp_path, path)])
    ledger = review_equal_period_days(ledger, 't', run_id='run-1', workspace=tmp_path, evidence_ids=['e1'])
    with pytest.raises(LedgerError, match='天数可比'):
        complete_task(ledger, 't', [{'requirement_id': 'period', 'evidence_ids': ['e2'], 'conclusion': '已比较'}], run_id='run-1')


def test_parquet_metadata_and_period_review_preserve_code_strings(tmp_path):
    pa = pytest.importorskip('pyarrow')
    pq = pytest.importorskip('pyarrow.parquet')
    path = tmp_path / 'periods.parquet'
    pq.write_table(pa.table({'period_days': [30, 30], '企业代码': ['001', '002']}), path)
    artifact = inspect_artifact(tmp_path, path)
    assert artifact['columns'] == ['period_days', '企业代码']
    assert artifact['rows'] == 2
    ledger = start_task(create_ledger({'tasks': [{'id': 't', 'name': 'trend'}]}, 'run-1'), 't', run_id='run-1')
    ledger = record_execution(ledger, 't', run_id='run-1', round_index=1, block_index=1,
                              language='python', success=True, artifacts=[artifact])
    assert review_equal_period_days(ledger, 't', run_id='run-1', workspace=tmp_path,
                                     evidence_ids=['e1'])['evidence'][-1]['success']

