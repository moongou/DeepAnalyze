"""Deterministic progress/answer gates; no model or business database calls."""
import json

import pytest

from analysis_task_runtime import AnalysisTaskRuntime, ControlStream, replace_task_coverage
from task_execution import TaskExecutionStore


def runtime(tmp_path, plan=None):
    return AnalysisTaskRuntime(TaskExecutionStore(tmp_path / 'configs'), 'alice', 's', 'run-1',
                               tmp_path / 'work', plan=plan)


def plan():
    return {'tasks': [{'id': '5.2', 'name': '重点清单', 'requirements': [
        {'id': 'entities', 'text': '企业清单', 'kind': 'artifact', 'columns': ['enterprise_id'], 'min_rows': 1},
        {'id': 'declarations', 'text': '报关单清单', 'kind': 'artifact', 'columns': ['declaration_no'], 'min_rows': 1},
    ]}]}


def progress(action, **fields):
    return '<TaskProgress>' + json.dumps({'action': action, 'task_id': '5.2', **fields}) + '</TaskProgress>'


def test_control_tags_and_premature_answer_never_stream_before_acceptance():
    stream = ControlStream()
    raw = '<Analyze>检查</Analyze>' + progress('start') + '<Code>x=1</Code><Answer>全完成</Answer>'
    shown = ''.join(stream.feed(char) for char in raw) + stream.finish()
    assert shown == '<Analyze>检查</Analyze><Code>x=1</Code>'


def test_missing_declaration_list_blocks_completion_and_early_answer(tmp_path):
    run = runtime(tmp_path, plan())
    assert not run.apply_progress(progress('start'))
    assert run.execution_task() == '5.2'
    workspace = tmp_path / 'work'
    workspace.mkdir()
    file = workspace / 'entities.csv'
    file.write_text('enterprise_id\n001\n')
    evidence = run.record_execution('5.2', 1, 1, 'python', 'saved', False, [file])
    error = run.apply_progress(progress('complete', requirement_results=[
        {'requirement_id': name, 'evidence_ids': [evidence['id']], 'conclusion': '已交付'}
        for name in ('entities', 'declarations')
    ]))
    assert error and not run.all_completed()
    assert run.final_answer('<Answer>全部完成</Answer>')[0] is False


def test_bounded_early_final_becomes_explicit_partial_delivery(tmp_path):
    run = runtime(tmp_path, plan())
    assert run.final_answer('<Answer>全部完成</Answer>')[0] is False
    accepted, answer = run.final_answer('<Answer>全部完成</Answer>')
    assert accepted
    assert '部分完成' in answer and '全部完成' not in answer
    assert '5.2' in answer


def test_changed_artifact_cannot_reuse_stale_success_evidence(tmp_path):
    basic = {'tasks': [{'id': '5.2', 'name': '清单', 'requirements': [
        {'id': 'entities', 'text': '企业清单', 'kind': 'artifact', 'columns': ['enterprise_id']},
    ]}]}
    run = runtime(tmp_path, basic)
    run.apply_progress(progress('start'))
    file = tmp_path / 'work' / 'entities.csv'
    file.parent.mkdir()
    file.write_text('enterprise_id\n001\n')
    evidence = run.record_execution('5.2', 1, 1, 'python', 'saved', False, [file])
    file.write_text('unrelated\nx\n')
    assert run.apply_progress(progress('complete', requirement_results=[{
        'requirement_id': 'entities', 'evidence_ids': [evidence['id']], 'conclusion': '完成',
    }]))
    assert not run.all_completed()


def test_report_completion_section_is_replaced_and_following_sections_survive(tmp_path):
    run = runtime(tmp_path, plan())
    report = '# 报告\n## 十一、任务完成情况\n全部完成\n## 十二、分析小结\n保留结论\n'
    result = replace_task_coverage(report, run.coverage_markdown())
    assert '全部完成' not in result
    assert '保留结论' in result
    assert '5.2' in result
    assert replace_task_coverage(result, run.coverage_markdown()) == result


def test_success_requires_each_requested_deliverable_and_then_releases_answer(tmp_path):
    run = runtime(tmp_path, plan())
    run.apply_progress(progress('start'))
    directory = tmp_path / 'work'
    directory.mkdir()
    files = [directory / 'entities.csv', directory / 'declarations.csv']
    files[0].write_text('enterprise_id\n001\n')
    files[1].write_text('declaration_no\nD001\n')
    evidence = run.record_execution('5.2', 1, 1, 'python', 'saved', False, files)
    assert not run.apply_progress(progress('complete', requirement_results=[
        {'requirement_id': name, 'evidence_ids': [evidence['id']], 'conclusion': '已交付'}
        for name in ('entities', 'declarations')
    ]))
    assert run.all_completed()
    accepted, answer = run.final_answer('<Answer>完成</Answer>')
    assert accepted and '已完成' in answer


def test_replacing_existing_plan_or_unknown_actions_is_rejected(tmp_path):
    run = runtime(tmp_path, plan())
    with pytest.raises(ValueError):
        run.accept_plan({'tasks': [{'id': 'x', 'name': '替代原要求'}]})
    assert run.apply_progress(progress('shell', command='bad'))


def test_nested_and_repeated_model_completion_sections_are_removed(tmp_path):
    run = runtime(tmp_path, plan())
    report = '# 报告\n## 任务完成情况\n全部完成\n### 任务5.2\n企业与报关单均交付\n## 结论\n保留结论\n## Task completion\n再次声称全部完成\n'
    result = replace_task_coverage(report, run.coverage_markdown())
    assert '企业与报关单均交付' not in result and '再次声称' not in result
    assert result.count('任务完成情况（系统验收）') == 1
    assert '保留结论' in result


def test_later_task_cannot_overwrite_already_accepted_evidence(tmp_path):
    tasks = [{'id': identifier, 'name': identifier, 'requirements': [{
        'id': 'r', 'text': '独立清单', 'kind': 'artifact', 'columns': [column], 'min_rows': 1,
    }]} for identifier, column in [('a', 'enterprise_id'), ('b', 'declaration_no')]]
    run = runtime(tmp_path, {'tasks': tasks})
    file = tmp_path / 'work' / 'same.csv'
    file.parent.mkdir()
    for identifier, column in [('a', 'enterprise_id'), ('b', 'declaration_no')]:
        run.apply_progress('<TaskProgress>' + json.dumps({'action': 'start', 'task_id': identifier}) + '</TaskProgress>')
        file.write_text(column + '\n001\n')
        evidence = run.record_execution(identifier, 1, 1, 'python', 'saved', False, [file])
        assert not run.apply_progress('<TaskProgress>' + json.dumps({'action': 'complete', 'task_id': identifier,
            'requirement_results': [{'requirement_id': 'r', 'evidence_ids': [evidence['id']], 'conclusion': '交付'}]}) + '</TaskProgress>')
    assert not run.all_completed()
    assert run.ledger['tasks'][0]['status'] != 'completed'


@pytest.mark.parametrize('days,accepted', [('30\n30', True), ('31\n25', False), ('30', False)])
def test_period_comparison_review_reads_actual_saved_values(tmp_path, days, accepted):
    selected = {'tasks': [{'id': '5.2', 'name': '可比窗口', 'requirements': [{
        'id': 'days', 'text': '同比环比窗口可比', 'kind': 'review',
        'review_check': 'equal_period_days', 'column': 'period_days',
    }]}]}
    run = runtime(tmp_path, selected)
    run.apply_progress(progress('start'))
    file = tmp_path / 'work' / 'periods.csv'
    file.parent.mkdir()
    file.write_text('period_days\n' + days + '\n')
    evidence = run.record_execution('5.2', 1, 1, 'sql', 'windows', False, [file])
    error = run.apply_progress(progress('complete', requirement_results=[{
        'requirement_id': 'days', 'evidence_ids': [evidence['id']], 'conclusion': '已核验',
    }]))
    assert bool(error) is not accepted
    assert run.ledger['evidence'][-1]['kind'] == 'review'
    assert run.ledger['evidence'][-1]['success'] is accepted
    assert run.store.load('alice', 's')['evidence'][-1]['success'] is accepted
    if not accepted:
        assert '比较窗口不足、缺失或天数不同' in error
        assert '本次' in error and '证据' in error
        assert '缺失、失败或其他任务' not in error
        assert run.ledger['tasks'][0]['status'] == 'awaiting_review'


def test_cross_task_review_evidence_remains_rejected_before_server_review(tmp_path):
    tasks = [{'id': identifier, 'name': identifier, 'requirements': [{
        'id': 'days', 'text': '窗口可比', 'kind': 'review',
        'review_check': 'equal_period_days', 'column': 'period_days',
    }]} for identifier in ('a', 'b')]
    run = runtime(tmp_path, {'tasks': tasks})
    file = tmp_path / 'work' / 'periods.csv'
    file.parent.mkdir()
    file.write_text('period_days\n30\n30\n')
    assert not run.apply_progress(progress('start', task_id='a'))
    evidence = run.record_execution('a', 1, 1, 'sql', 'windows', False, [file])
    result = [{'requirement_id': 'days', 'evidence_ids': [evidence['id']], 'conclusion': '已核验'}]
    assert not run.apply_progress(progress('complete', task_id='a', requirement_results=result))
    assert not run.apply_progress(progress('start', task_id='b'))
    previous_evidence_count = len(run.ledger['evidence'])
    error = run.apply_progress(progress('complete', task_id='b', requirement_results=result))
    assert '执行证据缺失、失败或已过期' in error
    assert len(run.ledger['evidence']) == previous_evidence_count
    assert run.ledger['tasks'][1]['status'] == 'in_progress'


def test_period_review_requires_resubmission_of_matching_comparison_evidence(tmp_path):
    selected = {'tasks': [{'id': '5.2', 'name': '可比窗口', 'requirements': [{
        'id': 'days', 'text': '窗口可比', 'kind': 'review',
        'review_check': 'equal_period_days', 'column': 'period_days',
    }]}]}
    run = runtime(tmp_path, selected)
    assert not run.apply_progress(progress('start'))
    directory = tmp_path / 'work'
    directory.mkdir()
    old_file = directory / 'old.csv'
    new_file = directory / 'new.csv'
    old_file.write_text('period_days\n31\n25\n')
    new_file.write_text('period_days\n30\n30\n')
    old = run.record_execution('5.2', 1, 1, 'sql', 'old', False, [old_file])
    new = run.record_execution('5.2', 2, 1, 'sql', 'new', False, [new_file])
    def complete(ids):
        return run.apply_progress(progress('complete', requirement_results=[{
            'requirement_id': 'days', 'evidence_ids': ids, 'conclusion': '核验',
        }]))
    assert '服务端同天数审查未通过' in complete([old['id'], new['id']])
    assert not run.all_completed()
    assert not complete([new['id']])
    assert run.all_completed()
    assert [e['success'] for e in run.ledger['evidence'] if e['kind'] == 'review'] == [False, True]


@pytest.mark.parametrize('missing', [True, False])
def test_non_review_invalid_execution_evidence_keeps_original_error(tmp_path, missing):
    run = runtime(tmp_path, plan())
    assert not run.apply_progress(progress('start'))
    failed = run.record_execution('5.2', 1, 1, 'sql', 'failed', True, [])
    identifier = 'e999' if missing else failed['id']
    error = run.apply_progress(progress('complete', requirement_results=[{
        'requirement_id': 'entities', 'evidence_ids': [identifier], 'conclusion': '交付',
    }]))
    assert '执行证据缺失、失败或已过期' in error
    assert '同天数审查' not in error


def test_cancelled_or_superseded_run_cannot_start_another_execution(tmp_path):
    run = runtime(tmp_path, plan())
    run.apply_progress(progress('start'))
    run.cancel('用户停止')
    with pytest.raises(ValueError):
        run.execution_task()
    resumed = AnalysisTaskRuntime(run.store, 'alice', 's', 'run-2', tmp_path / 'work')
    assert resumed.ledger['active_run_id'] == 'run-2'
    with pytest.raises(ValueError):
        run.execution_task()


def test_server_coverage_changes_refresh_report_hash_and_finish_is_persisted(tmp_path):
    selected = {'tasks': [{'id': '5.2', 'name': '报告', 'requirements': [{
        'id': 'report', 'text': '报告交付', 'kind': 'artifact', 'artifact_suffix': '.md',
    }]}]}
    run = runtime(tmp_path, selected)
    run.apply_progress(progress('start'))
    file = tmp_path / 'work' / 'report.md'
    file.parent.mkdir()
    file.write_text('# 报告\n内容')
    evidence = run.record_execution('5.2', 1, 1, 'python', 'saved', False, [file])
    run.apply_progress(progress('complete', requirement_results=[{
        'requirement_id': 'report', 'evidence_ids': [evidence['id']], 'conclusion': '报告已生成',
    }]))
    run.write_report_coverage(file, replace_task_coverage(file.read_text(), run.coverage_markdown()))
    assert run.all_completed()
    run.finish()
    assert run.store.load('alice', 's')['run_status'] == 'completed'


def test_report_coverage_failure_preserves_original_report(tmp_path, monkeypatch):
    import os
    run = runtime(tmp_path, plan())
    file = tmp_path / 'work' / 'report.md'
    file.parent.mkdir()
    file.write_text('# 原始报告\n原始内容')
    previous = file.read_bytes()
    def fail_publish(*args):
        raise OSError('test publishing failure')
    monkeypatch.setattr(os, 'replace', fail_publish)
    with pytest.raises(OSError):
        run.write_report_coverage(file, '# 新报告')
    assert file.read_bytes() == previous
    assert not list(file.parent.glob('*.tmp'))


def test_invalid_group_requirements_are_repaired_before_user_selection(tmp_path):
    run = runtime(tmp_path)
    invalid = {'tasks': [{'id': 'p', 'name': '组', 'requirements': [{'id': 'r', 'text': '不能丢失'}],
                         'children': [{'id': 'c', 'name': '子'}]}]}
    assert not run.validate_plan(invalid)


def test_protocol_recovery_budget_resets_after_successful_execution(tmp_path):
    run = runtime(tmp_path, plan())
    run.apply_progress(progress('start'))
    for _ in range(3):
        assert run.apply_progress(progress('unknown'))
    run.record_execution('5.2', 1, 1, 'python', '实际成功推进', False, [])
    assert run.protocol_errors == 0
    assert run.apply_progress(progress('unknown'))
    assert run.protocol_errors == 1


def test_empty_rounds_repeated_start_and_failed_execution_do_not_reset_budget(tmp_path):
    run = runtime(tmp_path, plan())
    run.apply_progress(progress('start'))
    assert run.apply_progress(progress('unknown'))
    assert not run.apply_progress('<Analyze>继续思考</Analyze>')
    assert not run.apply_progress(progress('start'))
    run.record_execution('5.2', 1, 1, 'python', '执行失败', True, [])
    assert run.protocol_errors == 1


def test_json_repair_feedback_is_strict_and_tells_model_to_escape_quotes(tmp_path):
    run = runtime(tmp_path, plan())
    error = run.apply_progress('<TaskProgress>{"action":"start","task_id":"5.2}</TaskProgress>')
    assert 'JSON' in error and '转义' in error
    assert run.ledger['tasks'][0]['status'] == 'pending'
    assert run.protocol_errors == 1


def test_confirmed_plan_prompt_does_not_request_another_tree(tmp_path):
    run = runtime(tmp_path, plan())
    assert '首先输出合法 <TaskTree>' not in run.prompt()
    assert '禁止再次输出TaskTree' in run.prompt()
    assert '首先输出合法 <TaskTree>' in runtime(tmp_path / 'fresh').prompt()


def test_first_valid_start_resets_budget_but_repeat_after_execution_does_not(tmp_path):
    run = runtime(tmp_path, plan())
    assert run.apply_progress(progress('unknown'))
    assert not run.apply_progress(progress('start'))
    assert run.protocol_errors == 0
    run.record_execution('5.2', 1, 1, 'python', 'success', False, [])
    assert run.apply_progress(progress('unknown'))
    assert not run.apply_progress(progress('start'))
    assert run.protocol_errors == 1


def test_oversized_progress_responses_also_consume_recovery_budget(tmp_path):
    run = runtime(tmp_path, plan())
    assert run.apply_progress('x' * 2_000_001)
    assert run.protocol_errors == 1


def test_custom_request_can_expand_into_verified_children_without_replacing_original(tmp_path):
    run = runtime(tmp_path, {'tasks': [{'id': '5.2', 'name': '自定义要求',
                                      'description': '交付企业清单和完整报告'}]})
    original_plan = run.ledger['original_plan']
    children = [{'id': identifier, 'name': label, 'requirements': [requirement]}
                for identifier, label, requirement in [
        ('list', '企业清单', {'id': 'r', 'text': '实际企业主键', 'kind': 'artifact',
                           'columns': ['enterprise_id'], 'min_rows': 1}),
        ('report', '完整报告', {'id': 'r', 'text': '报告正文', 'kind': 'artifact',
                             'artifact_suffix': '.md'}),
    ]]
    assert run.apply_progress(progress('start'))
    assert not run.apply_progress(progress('expand', children=children, reason='把原要求细化为独立交付'))
    assert run.protocol_errors == 0
    assert run.ledger['original_plan'] == original_plan
    directory = tmp_path / 'work'
    directory.mkdir()
    for identifier, filename, content in [('list', 'entities.csv', 'enterprise_id\n001\n'),
                                           ('report', 'report.md', '# 完整报告\n分析正文')]:
        assert not run.apply_progress(progress('start', task_id=identifier))
        file = directory / filename
        file.write_text(content)
        evidence = run.record_execution(identifier, 1, 1, 'python', '已交付', False, [file])
        assert not run.apply_progress(progress('complete', task_id=identifier, requirement_results=[{
            'requirement_id': 'r', 'evidence_ids': [evidence['id']], 'conclusion': '已由实际产物核验',
        }]))
    assert run.all_completed()
    assert run.ledger['tasks'][0]['description'] == '交付企业清单和完整报告'


def test_custom_task_expansion_still_rejects_weak_children(tmp_path):
    run = runtime(tmp_path, {'tasks': [{'id': '5.2', 'name': '必须交付实际清单'}]})
    assert run.apply_progress(progress('expand', children=[{'id': 'child', 'name': '仅执行'}], reason='细化'))
    assert run.ledger['tasks'][0]['child_ids'] == []
    assert not run.all_completed()


def test_implicit_custom_requirement_must_expand_before_any_execution(tmp_path):
    run = runtime(tmp_path, {'tasks': [{'id': '5.2', 'name': '自定义要求',
                                      'description': '完整分析并交付风险清单'}]})
    previous = run.ledger
    error = run.apply_progress(progress('start'))
    assert 'expand' in error
    assert run.ledger == previous == run.store.load('alice', 's')
    assert run.ledger['tasks'][0]['status'] == 'pending'
    assert run.ledger['evidence'] == []
    with pytest.raises(ValueError):
        run.execution_task()


def test_explicit_basic_execution_remains_basic_and_cannot_become_full_acceptance(tmp_path):
    run = runtime(tmp_path, {'tasks': [{'id': '5.2', 'name': '仅执行核验', 'requirements': [
        {'id': 'basic', 'text': '执行过程无错误', 'kind': 'execution'},
    ]}]})
    assert not run.apply_progress(progress('start'))
    evidence = run.record_execution('5.2', 1, 1, 'python', '运行成功', False, [])
    assert not run.apply_progress(progress('complete', requirement_results=[{
        'requirement_id': 'basic', 'evidence_ids': [evidence['id']], 'conclusion': '仅证实运行成功',
    }]))
    assert run.ledger['tasks'][0]['status'] == 'completed'
    assert not run.ledger['tasks'][0]['acceptance_verified']
    assert not run.all_completed()


@pytest.mark.parametrize('chunk_size', [1, 7, 1000])
def test_confirmed_plan_stream_resumes_after_repeated_tree(chunk_size):
    raw = '<Analyze>之前</Analyze><TaskTree>{"tasks":[]}</TaskTree>'
    raw += progress('start') + '<Analyze>继续执行</Analyze><Code>print(1)</Code>'
    raw += '<Answer>尚未验收不可展示</Answer>'
    stream = ControlStream(confirmed_plan=True)
    shown = ''.join(stream.feed(raw[index:index + chunk_size])
                    for index in range(0, len(raw), chunk_size)) + stream.finish()
    assert shown == '<Analyze>之前</Analyze><Analyze>继续执行</Analyze><Code>print(1)</Code>'


def test_unconfirmed_tree_still_suppresses_following_unvalidated_content():
    stream = ControlStream()
    shown = stream.feed('<Analyze>规划</Analyze><TaskTree>{"tasks":[]}</TaskTree>')
    shown += stream.feed('<Analyze>不得擅自执行</Analyze><Code>print(1)</Code>') + stream.finish()
    assert shown == '<Analyze>规划</Analyze>'
