"""Typed local SQL artifacts. No runtime downloads or implicit CSV retyping."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import tempfile
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence


def _arrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError('缺少离线组件 pyarrow；请使用包含该组件的镜像或审核后的离线依赖包。') from exc
    return pa, pq


def _declared_type(value, pa):
    if isinstance(value, pa.DataType):
        return value
    name = str(value).strip().lower()
    decimal = re.fullmatch(r'(?:decimal|numeric)\((\d+),\s*(\d+)\)', name)
    if decimal:
        precision, scale = map(int, decimal.groups())
        return (pa.decimal128 if precision <= 38 else pa.decimal256)(precision, scale)
    aliases = {'text': 'string', 'varchar': 'string', 'bigint': 'int64',
               'integer': 'int32', 'int': 'int32', 'smallint': 'int16',
               'double': 'float64', 'float': 'float32', 'boolean': 'bool',
               'date': 'date32', 'datetime': 'timestamp[us]', 'timestamp': 'timestamp[us]'}
    return pa.type_for_alias(aliases.get(name, name))


def _table(rows, columns, column_types):
    pa, _ = _arrow()
    if not columns or len(set(columns)) != len(columns):
        raise ValueError('数据集字段必须非空且名称唯一。请为重复 SQL 字段设置别名。')
    if any(not isinstance(name, str) or not name for name in columns):
        raise ValueError('字段名称必须是非空字符串。')
    if any(len(row) != len(columns) for row in rows):
        raise ValueError('数据行与字段数量不一致。')
    arrays = []
    for index, name in enumerate(columns):
        values = [row[index] for row in rows]
        declared = column_types.get(name) if column_types else None
        dtype = _declared_type(declared, pa) if declared is not None else pa.infer_type(values)
        # safe=True rejects decimal rescaling/overflow instead of rounding business values.
        arrays = [*arrays, pa.array(values, type=dtype, safe=True)]
    return pa.Table.from_arrays(arrays, names=columns)


def _json_value(value):
    if isinstance(value, (Decimal, date, datetime, time)):
        return value.isoformat() if hasattr(value, 'isoformat') else str(value)
    if isinstance(value, bytes):
        return {'encoding': 'hex', 'value': value.hex()}
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def _hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def write_dataset(rows: Sequence[Sequence[Any]], columns: Sequence[str],
                  output_path: str | Path, provenance: Mapping[str, Any],
                  column_types: Mapping[str, Any] | None = None,
                  csv_compat: bool = True) -> dict:
    """Write native DB values, Parquet primary plus optional legacy CSV companion.

    Caller supplies an authorized workspace path and sanitized provenance (no credentials).
    Parquet preserves null versus empty string; CSV companion cannot preserve this distinction.
    """
    _, pq = _arrow()
    table = _table(rows, list(columns), column_types)
    path = Path(output_path).with_suffix('.parquet')
    schema = [{'name': field.name, 'type': str(field.type),
               'type_unknown': str(field.type) == 'null'} for field in table.schema]
    metadata = {'format_version': 1, 'format': 'parquet', 'row_count': table.num_rows,
                'columns': list(columns), 'schema': schema, 'provenance': dict(provenance),
                'created_at': datetime.now(timezone.utc).isoformat(),
                'csv_limitations': ['CSV 不保留字段类型，空值与空字符串可能混淆。'] if csv_compat else []}
    # Validate metadata before creating output; unsupported values must not leave partial files.
    json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.dataset-', dir=path.parent) as staging:
        staged = Path(staging) / path.name
        pq.write_table(table, staged, compression='zstd', row_group_size=65536)
        metadata = {**metadata, 'sha256': _hash(staged)}
        staged_meta = staged.with_suffix('.metadata.json')
        staged_meta.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        if csv_compat:
            with staged.with_suffix('.csv').open('w', encoding='utf-8-sig', newline='') as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                writer.writerows(rows)
            os.replace(staged.with_suffix('.csv'), path.with_suffix('.csv'))
        os.replace(staged, path)
        os.replace(staged_meta, path.with_suffix('.metadata.json'))
    return {**metadata, 'parquet_path': str(path),
            'csv_path': str(path.with_suffix('.csv')) if csv_compat else None,
            'metadata_path': str(path.with_suffix('.metadata.json'))}


def preview_dataset(path: str | Path, max_rows: int = 10,
                    columns: Sequence[str] | None = None) -> dict:
    """Bounded batch preview; caller authorizes local file access before invocation."""
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 1000:
        raise ValueError('预览行数必须为 1–1000。')
    _, pq = _arrow()
    with pq.ParquetFile(Path(path)) as file:
        names = list(columns) if columns is not None else file.schema_arrow.names
        if not set(names).issubset(file.schema_arrow.names):
            raise ValueError('预览字段不存在。')
        batch = next(file.iter_batches(batch_size=max_rows, columns=names), None)
        return {'columns': names, 'rows': _json_value(batch.to_pylist()) if batch else [],
                'row_count': file.metadata.num_rows,
                'preview_count': batch.num_rows if batch else 0}


def export_dataset_csv(path: str | Path, output_path: str | Path) -> dict:
    """Export by bounded batches, retaining Decimal textual precision for legacy consumers."""
    _, pq = _arrow()
    destination = Path(output_path)
    if Path(path).resolve() == destination.resolve():
        raise ValueError('CSV 导出不得覆盖 Parquet 原文件。')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with pq.ParquetFile(Path(path)) as source:
        with tempfile.TemporaryDirectory(prefix='.csv-', dir=destination.parent) as staging:
            staged = Path(staging) / 'export.csv'
            with staged.open('w', encoding='utf-8-sig', newline='') as handle:
                writer = csv.writer(handle)
                writer.writerow(source.schema_arrow.names)
                for batch in source.iter_batches(batch_size=8192):
                    writer.writerows(tuple(row[name] for name in source.schema_arrow.names)
                                     for row in batch.to_pylist())
            digest = _hash(staged)
            os.replace(staged, destination)
        return {'csv_path': str(destination), 'row_count': source.metadata.num_rows,
                'sha256': digest,
                'limitations': ['CSV 不保留字段类型，空值与空字符串可能混淆；编码列请按文本读取。']}
