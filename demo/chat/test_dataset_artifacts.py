import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
import pyarrow.parquet as pq

from dataset_artifacts import write_dataset, preview_dataset, export_dataset_csv


def test_roundtrip_preserves_business_types(tmp_path):
    rows = [('0010', Decimal('123456789012345.6700'), date(2026, 1, 2), None, ''),
            ('0020', Decimal('0.0001'), None, None, None)]
    result = write_dataset(rows, ['code', 'amount', 'day', 'unknown', 'text'],
                           tmp_path / 'result.parquet', {'truncated': True})
    assert pq.read_table(result['parquet_path']).to_pylist()[0] == dict(zip(
        ['code', 'amount', 'day', 'unknown', 'text'], rows[0]))
    metadata = json.loads((tmp_path / 'result.metadata.json').read_text())
    assert metadata['provenance']['truncated'] is True
    assert metadata['schema'][3]['type_unknown'] is True
    assert result['csv_path'] == str(tmp_path / 'result.csv')
    assert len(result['sha256']) == 64


def test_declared_schema_empty_and_preview_bound(tmp_path):
    result = write_dataset([], ['code', 'amount'], tmp_path / 'empty.parquet', {},
                           column_types={'code': 'string', 'amount': 'decimal(20,4)'},
                           csv_compat=False)
    assert str(pq.read_schema(result['parquet_path']).field('amount').type) == 'decimal128(20, 4)'
    assert preview_dataset(result['parquet_path'])['rows'] == []
    assert result['csv_path'] is None
    with pytest.raises(ValueError):
        preview_dataset(result['parquet_path'], max_rows=10001)


def test_preview_returns_exact_json_values(tmp_path):
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = write_dataset([(Decimal('1.20'), stamp)] * 20, ['amount', 'time'],
                           tmp_path / 'result.parquet', {})
    preview = preview_dataset(result['parquet_path'], max_rows=2, columns=['amount'])
    assert preview['rows'] == [{'amount': '1.20'}, {'amount': '1.20'}]
    assert preview['row_count'] == 20


@pytest.mark.parametrize('rows,columns,types', [([(1,)], ['a', 'b'], None),
    ([(1,2)], ['a','a'], None), ([(Decimal('1.234'),)], ['a'], {'a':'decimal(4,2)'})])
def test_invalid_or_lossy_inputs_fail_before_publication(tmp_path, rows, columns, types):
    with pytest.raises(ValueError):
        write_dataset(rows, columns, tmp_path / 'bad.parquet', {}, column_types=types)
    assert not (tmp_path / 'bad.parquet').exists()


def test_export_preserves_decimal_text_and_quotes(tmp_path):
    import csv
    result = write_dataset([('001', Decimal('9007199254740993.01'), 'a,b')],
                           ['code', 'money', 'text'], tmp_path / 'data.parquet', {}, csv_compat=False)
    exported = export_dataset_csv(result['parquet_path'], tmp_path / 'download.csv')
    with open(exported['csv_path'], encoding='utf-8-sig', newline='') as handle:
        assert list(csv.reader(handle))[1] == ['001', '9007199254740993.01', 'a,b']


def test_missing_dependency_explicit_offline_error(monkeypatch, tmp_path):
    import builtins
    original = builtins.__import__
    def importing(name, *args, **kwargs):
        if name == 'pyarrow':
            raise ImportError('not installed')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', importing)
    with pytest.raises(RuntimeError, match='离线组件'):
        write_dataset([(1,)], ['a'], tmp_path / 'data.parquet', {})


def test_metadata_validation_and_unknown_preview_column(tmp_path):
    with pytest.raises(TypeError):
        write_dataset([(1,)], ['a'], tmp_path / 'bad.parquet', {'bad': object()})
    assert not (tmp_path / 'bad.parquet').exists()
    result = write_dataset([(1,)], ['a'], tmp_path / 'good.parquet', {})
    with pytest.raises(ValueError, match='不存在'):
        preview_dataset(result['parquet_path'], columns=['missing'])
