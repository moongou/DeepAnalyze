"""Small server checks operate on actual artifact bytes, not model claims."""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation

from .artifacts import _artifact_path, inspect_artifact
from .contracts import LedgerError, require_run, text
from .ledger import _successful_evidence, record_review

MAX_REVIEW_ROWS = 100_000


def _column_values(workspace, artifact, column):
    current = inspect_artifact(workspace, artifact['path'])
    if current['sha256'] != artifact['sha256']:
        raise LedgerError('产物在执行后发生变化，请重新执行并登记证据')
    if column not in current['columns']:
        return []
    if current['rows'] > MAX_REVIEW_ROWS:
        raise LedgerError('审查数据超过检查限额')
    _, path = _artifact_path(workspace, current['path'])
    if path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as handle:
            return [row.get(column) for row in csv.DictReader(handle)]
    from pyarrow.parquet import read_table
    return read_table(path, columns=[column]).column(column).to_pylist()


def _equal_positive_integers(values):
    if len(values) < 2:
        return False
    try:
        numbers = [Decimal(str(value)) for value in values]
        return all(number.is_finite() and number > 0 and number == number.to_integral_value()
                   and number == numbers[0] for number in numbers)
    except (InvalidOperation, ValueError, TypeError):
        return False


def review_equal_period_days(ledger, task_id, *, run_id, workspace,
                             evidence_ids, column='period_days'):
    require_run(ledger, run_id)
    column = text(column, '时间窗口字段', 256)
    evidence = _successful_evidence(ledger, task_id, evidence_ids)
    artifacts = [artifact for item in evidence if item['kind'] == 'execution'
                 for artifact in item.get('artifacts', [])]
    values = [value for artifact in artifacts for value in _column_values(workspace, artifact, column)]
    passed = _equal_positive_integers(values)
    summary = '各比较窗口天数相同且为正整数' if passed else '比较窗口不足、缺失或天数不同，不能视为同天数比较'
    return record_review(ledger, task_id, run_id=run_id, check='equal_period_days', passed=passed,
                         evidence_ids=evidence_ids, summary=summary,
                         details={'column': column, 'values_checked': len(values)})
