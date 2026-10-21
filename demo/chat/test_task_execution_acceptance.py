"""Adversarial acceptance claims cannot promote basic execution to verification."""
import pytest

from task_execution import (
    LedgerError, complete_task, create_ledger, inspect_artifact,
    ledger_summary, record_execution, start_task,
)


def finish(requirements, artifacts=()):
    ledger = create_ledger({'tasks': [{'id': '5.2', 'name': '双清单', 'requirements': requirements}]}, 'run')
    ledger = start_task(ledger, '5.2', run_id='run')
    ledger = record_execution(ledger, '5.2', run_id='run', round_index=1, block_index=1,
                              language='python', success=True, artifacts=artifacts, summary='ok')
    return complete_task(ledger, '5.2', [
        {'requirement_id': item['id'], 'evidence_ids': ['e1'], 'conclusion': '已完成'}
        for item in requirements], run_id='run')


def test_two_lists_mislabeled_execution_are_only_basic_execution():
    ledger = finish([{'id': 'enterprise', 'text': '企业清单', 'kind': 'execution'},
                     {'id': 'declaration', 'text': '报关单清单', 'kind': 'execution'}])
    assert ledger['tasks'][0]['status'] == 'completed'
    assert ledger['tasks'][0]['acceptance_verified'] is False
    assert ledger_summary(ledger)['all_completed'] is False


def test_suffix_only_empty_csv_cannot_verify_two_delivery_requirements(tmp_path):
    path = tmp_path / 'unrelated.csv'
    path.write_text('unrelated_header\n', encoding='utf-8')
    ledger = finish([{'id': item, 'text': item, 'kind': 'artifact', 'artifact_suffix': '.csv'}
                     for item in ('企业清单', '报关单清单')], [inspect_artifact(tmp_path, path)])
    assert ledger['tasks'][0]['status'] == 'completed'
    assert ledger['tasks'][0]['acceptance_verified'] is False
    assert ledger_summary(ledger)['all_completed'] is False


def test_mixed_execution_and_structured_delivery_is_only_partial_verification(tmp_path):
    path = tmp_path / 'enterprise.csv'
    path.write_text('企业名称\n企业甲', encoding='utf-8')
    ledger = finish([
        {'id': 'enterprise', 'text': '企业清单', 'kind': 'artifact',
         'artifact_suffix': '.csv', 'columns': ['企业名称'], 'min_rows': 1},
        {'id': 'declaration', 'text': '报关单清单', 'kind': 'execution'},
    ], [inspect_artifact(tmp_path, path)])
    assert ledger['tasks'][0]['acceptance_verified'] is False
    assert ledger_summary(ledger)['all_completed'] is False


def test_one_actual_table_with_both_keys_can_verify_both_clear_requirements(tmp_path):
    path = tmp_path / 'both_lists.csv'
    path.write_text('企业名称,报关单号\n企业甲,001', encoding='utf-8')
    ledger = finish([
        {'id': item, 'text': item, 'kind': 'artifact', 'artifact_suffix': '.csv',
         'columns': [column], 'min_rows': 1}
        for item, column in (('enterprise', '企业名称'), ('declaration', '报关单号'))
    ], [inspect_artifact(tmp_path, path)])
    assert ledger['tasks'][0]['acceptance_verified'] is True
    assert ledger_summary(ledger)['all_completed'] is True


@pytest.mark.parametrize('allow_empty,expected', [(False, False), (True, True)])
def test_zero_result_requires_explicit_visible_empty_result_acceptance(tmp_path, allow_empty, expected):
    path = tmp_path / 'zero_cases.csv'
    path.write_text('报关单号\n', encoding='utf-8')
    ledger = finish([{'id': 'declarations', 'text': '报关单清单', 'kind': 'artifact',
                      'artifact_suffix': '.csv', 'columns': ['报关单号'],
                      'allow_empty': allow_empty}], [inspect_artifact(tmp_path, path)])
    assert ledger['tasks'][0]['requirements'][0]['allow_empty'] is allow_empty
    assert ledger['tasks'][0]['acceptance_verified'] is expected
    assert ledger_summary(ledger)['all_completed'] is expected


def test_report_markdown_delivery_is_verified_without_claiming_its_facts(tmp_path):
    path = tmp_path / 'report.md'
    path.write_text('# 研判报告\n\n结论及其限制。', encoding='utf-8')
    ledger = finish([{'id': 'report', 'text': '报告文件', 'kind': 'artifact', 'artifact_suffix': '.md'}],
                     [inspect_artifact(tmp_path, path)])
    assert ledger['tasks'][0]['acceptance_verified'] is True
    assert ledger_summary(ledger)['all_completed'] is True


def test_plain_text_cannot_masquerade_as_pdf_delivery(tmp_path):
    path = tmp_path / 'fake.pdf'
    path.write_text('the report was completed', encoding='utf-8')
    with pytest.raises(LedgerError, match='PDF'):
        inspect_artifact(tmp_path, path)


def test_pdf_delivery_requires_both_signature_and_eof_marker(tmp_path):
    path = tmp_path / 'report.pdf'
    path.write_bytes(b'%PDF-1.7\nbody without end marker')
    with pytest.raises(LedgerError, match='PDF'):
        inspect_artifact(tmp_path, path)
    path.write_bytes(b'%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n')
    assert inspect_artifact(tmp_path, path)['format_verified'] is True


def test_parent_verification_is_derived_from_all_verified_children(tmp_path):
    requirements = [{'id': 'report', 'text': '报告', 'kind': 'artifact', 'artifact_suffix': '.md'}]
    ledger = create_ledger({'tasks': [{'id': 'parent', 'name': '交付', 'children': [
        {'id': 'leaf', 'name': '报告', 'requirements': requirements}]}]}, 'run')
    path = tmp_path / 'report.md'
    path.write_text('# 结果\n\n已记录限制。', encoding='utf-8')
    ledger = start_task(ledger, 'leaf', run_id='run')
    ledger = record_execution(ledger, 'leaf', run_id='run', round_index=1, block_index=1,
                              language='python', success=True, artifacts=[inspect_artifact(tmp_path, path)])
    ledger = complete_task(ledger, 'leaf', [{'requirement_id': 'report', 'evidence_ids': ['e1'],
                                            'conclusion': '报告已导出'}], run_id='run')
    assert ledger['tasks'][0]['acceptance_verified'] is True
