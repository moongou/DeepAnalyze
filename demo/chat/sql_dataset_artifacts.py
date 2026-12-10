"""SQL artifact publication with explicit legacy compatibility diagnostics."""
import csv
import hashlib
import os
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


def sql_preview_budget():
    """回显预算（字符）；默认 12000，可用环境变量 DEEPANALYZE_SQL_PREVIEW_CHARS 调整。"""
    raw = str(os.environ.get('DEEPANALYZE_SQL_PREVIEW_CHARS') or '').strip()
    try:
        return max(2000, int(raw)) if raw else 12000
    except ValueError:
        return 12000


def render_sql_preview(columns, rows, budget_chars=None, max_cell_chars=80, max_rows=20, min_rows=2):
    """SQL 结果回显：字段全部列出，只按宽度调整行数。

    宽表（字段多）只回显两三行，窄表多几行；单元格过长时截断该单元格，不砍掉后面的列。
    返回 (预览文本, 说明, 统计)。行和列都完整的明细在物化的数据文件里。
    """
    names = [str(column) for column in columns]
    width = len(names)
    total_rows = len(rows)
    if not rows:
        return '(query returned no rows)', '', {'rows_total': 0, 'rows_shown': 0, 'columns_total': width, 'cell_chars': max_cell_chars}
    budget = sql_preview_budget() if budget_chars is None else max(0, int(budget_chars))
    # 单元格上限随总宽度收紧：几百个字段的宽表也放得下全部字段。
    cell_limit = max(16, min(max_cell_chars, budget // (width * min_rows) - 3)) if width else max_cell_chars
    cells_rows = []
    lengths = [0] * width
    for row in rows[:max_rows]:
        cells = []
        for index in range(width):
            value = '(null)' if (index >= len(row) or row[index] is None) else str(row[index])
            if len(value) > cell_limit:
                value = value[:cell_limit - 1] + '…'
            lengths[index] = max(lengths[index], len(value))
            cells.append(value)
        cells_rows.append(cells)
    row_chars = sum(lengths) + 3 * max(0, width - 1)
    rows_shown = max(min_rows, min(len(cells_rows), budget // row_chars)) if row_chars else len(cells_rows)
    header = ' | '.join(names)
    lines = [header, *[' | '.join(cells) for cells in cells_rows[:rows_shown]]]
    notes = ([f'下方预览列出全部 {width} 个字段和全部 {total_rows} 行'] if rows_shown >= total_rows
             else [f'下方预览列出全部 {width} 个字段、前 {rows_shown}/{total_rows} 行'])
    if rows_shown < total_rows:
        # 行数是被宽度挤掉的，还是到了预览上限。
        notes.append('结果较宽，已自动减少行数' if rows_shown < min(total_rows, max_rows) else f'预览最多列出 {max_rows} 行')
        if cell_limit < max_cell_chars:
            notes[-1] += f'，单元格超过 {cell_limit} 字符截断'
    elif cell_limit < max_cell_chars:
        notes.append(f'结果较宽，单元格超过 {cell_limit} 字符截断')
    notes.append('数据文件包含本次物化结果的全部字段与行。')
    return '\n'.join(lines), '；'.join(notes), {
        'rows_total': total_rows, 'rows_shown': rows_shown, 'columns_total': width, 'cell_chars': cell_limit,
    }
