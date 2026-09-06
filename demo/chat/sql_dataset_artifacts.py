"""SQL artifact publication with explicit legacy compatibility diagnostics."""
import csv
import hashlib
from pathlib import Path

from dataset_artifacts import write_dataset


def materialize_sql_dataset(rows, columns, path, *, source_id, dialect, sql, truncated):
    provenance = {'source_id': str(source_id), 'dialect': str(dialect),
                  'query_sha256': hashlib.sha256(sql.encode('utf-8')).hexdigest(),
                  'truncated': bool(truncated)}
    try:
        result = write_dataset(rows, columns, path, provenance)
        return {**result, 'output_path': result['parquet_path'], 'diagnostic': ''}
    except (ValueError, TypeError, RuntimeError, OverflowError) as exc:
        # Driver-specific objects can be valid CSV values but unsupported Arrow values.
        # Never mask disk/permission failures or install dependencies at runtime.
        target = Path(path).with_suffix('.csv')
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        diagnostic = ('Parquet 未生成，已明确使用 CSV 兼容格式；字段类型需读取时指定。'
                      f'转换错误类别：{type(exc).__name__}；请检查离线 pyarrow 与返回字段类型。')
        return {'output_path': str(target), 'csv_path': str(target),
                'parquet_path': None, 'metadata_path': None, 'diagnostic': diagnostic}


def sql_artifact_notes(artifact):
    if artifact['parquet_path']:
        return (f"[CSV Compatibility] generated/{Path(artifact['csv_path']).name}\n"
                f"[Dataset Metadata] generated/{Path(artifact['metadata_path']).name}\n"
                '[Dataset Read] Python: pandas.read_parquet(path, engine="pyarrow", dtype_backend="pyarrow"); preserve Decimal and string codes. R: use CSV companion when arrow is unavailable.\n')
    return f"[Dataset Warning] {artifact['diagnostic']}\n"
