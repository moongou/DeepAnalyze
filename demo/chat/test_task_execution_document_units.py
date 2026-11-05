"""Document delivery must not be tested with tabular row-count units."""
from copy import deepcopy

import pytest

from task_execution import (
    LedgerError, complete_task, create_ledger, inspect_artifact,
    ledger_summary, record_execution, start_task,
)
from task_execution.artifacts import valid_artifact
from task_execution.contracts import requirement


def document_plan(suffix, minimum=1):
    return {'tasks': [{'id': 'report', 'name': '最终报告成稿', 'requirements': [
        {'id': 'delivery', 'text': '报告成稿文件已交付', 'kind': 'artifact',
         'artifact_suffix': suffix, 'min_rows': minimum}]}]}


def complete_report(ledger, artifact):
    ledger = start_task(ledger, 'report', run_id='run')
    ledger = record_execution(ledger, 'report', run_id='run', round_index=1,
                              block_index=1, language='python', success=True,
                              artifacts=[artifact])
    return complete_task(ledger, 'report', [{'requirement_id': 'delivery',
        'evidence_ids': ['e1'], 'conclusion': '文件内容与格式已检查'}], run_id='run')


@pytest.mark.parametrize('suffix', ['.md', '.markdown', '.pdf', '.MD', '.PDF'])
def test_document_row_unit_is_normalized_with_declared_value_and_original_plan_preserved(suffix):
    plan = document_plan(suffix)
    before = deepcopy(plan)

    ledger = create_ledger(plan, 'run')
    parsed = ledger['tasks'][0]['requirements'][0]

    assert parsed['min_rows'] == 0
    assert parsed['declared_min_rows'] == 1
    assert parsed['normalization_note']
    assert '表格行数' in parsed['normalization_note']
    assert parsed['text'] == before['tasks'][0]['requirements'][0]['text']
    assert ledger['original_plan'] == before
    assert plan == before


@pytest.mark.parametrize('suffix', ['.md', '.markdown', '.pdf'])
def test_valid_document_can_complete_without_fabricating_table_rows(tmp_path, suffix):
    path = tmp_path / ('report' + suffix)
    path.write_bytes(b'%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n' if suffix == '.pdf'
                     else '# 报告\n\n研究结论及限制。'.encode('utf-8'))
    artifact = inspect_artifact(tmp_path, path)

    ledger = complete_report(create_ledger(document_plan(suffix), 'run'), artifact)

    assert artifact['rows'] is None
    assert ledger['tasks'][0]['acceptance_verified'] is True
    assert ledger_summary(ledger)['all_completed'] is True


@pytest.mark.parametrize('suffix', ['.md', '.markdown'])
def test_blank_document_still_cannot_pass_strong_acceptance(tmp_path, suffix):
    path = tmp_path / ('blank' + suffix)
    path.write_text(' \n\t', encoding='utf-8')
    artifact = inspect_artifact(tmp_path, path)

    ledger = complete_report(create_ledger(document_plan(suffix), 'run'), artifact)

    assert ledger['tasks'][0]['acceptance_verified'] is False
    assert ledger_summary(ledger)['all_completed'] is False


def test_non_pdf_bytes_cannot_satisfy_normalized_pdf_requirement(tmp_path):
    path = tmp_path / 'fake.pdf'
    path.write_text('报告已经完成', encoding='utf-8')
    with pytest.raises(LedgerError, match='PDF'):
        inspect_artifact(tmp_path, path)


@pytest.mark.parametrize('suffix', ['.csv', '.parquet', '.xlsx', '.txt'])
def test_non_document_requirements_keep_their_real_row_limits(suffix):
    value = {'text': '至少三条记录', 'kind': 'artifact', 'artifact_suffix': suffix,
             'columns': ['企业名称'], 'min_rows': 3}

    parsed = requirement(value, 'table', 0)

    assert parsed['min_rows'] == 3
    assert 'declared_min_rows' not in parsed
    artifact = {'verified': True, 'path': 'data' + suffix, 'sha256': '0' * 64,
                'columns': ['企业名称'], 'rows': 2}
    assert valid_artifact(artifact, parsed) is False


@pytest.mark.parametrize('suffix', ['.md', '.markdown', '.pdf'])
def test_explicit_columns_in_document_requirement_are_not_silently_removed(suffix):
    parsed = requirement({'text': '保留明确字段约束', 'kind': 'artifact',
                          'artifact_suffix': suffix, 'columns': ['企业名称'],
                          'min_rows': 1}, 'report', 0)

    assert parsed['min_rows'] == 1
    assert parsed['columns'] == ['企业名称']
    assert 'declared_min_rows' not in parsed


@pytest.mark.parametrize('kind', ['execution', 'review'])
def test_non_artifact_checks_do_not_receive_document_unit_normalization(kind):
    parsed = requirement({'text': '既有检查语义', 'kind': kind, 'artifact_suffix': '.md',
                          'min_rows': 1, 'review_check': 'equal_period_days'}, 'check', 0)
    assert parsed['min_rows'] == 1
    assert 'normalization_note' not in parsed


def test_document_with_no_declared_row_limit_does_not_gain_fake_normalization():
    parsed = requirement(document_plan('.md', 0)['tasks'][0]['requirements'][0], 'report', 0)
    assert parsed['min_rows'] == 0
    assert 'normalization_note' not in parsed


def test_document_larger_count_limit_is_not_silently_reduced():
    parsed = requirement(document_plan('.md', 2)['tasks'][0]['requirements'][0], 'report', 0)
    assert parsed['min_rows'] == 2
    assert 'declared_min_rows' not in parsed
    assert 'normalization_note' not in parsed


@pytest.mark.parametrize('minimum', [True, -1, '1', 10_000_001])
def test_invalid_row_counts_are_rejected_before_document_normalization(minimum):
    with pytest.raises(LedgerError, match='验收行数'):
        create_ledger(document_plan('.md', minimum), 'run')
