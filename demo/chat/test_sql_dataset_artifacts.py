from decimal import Decimal
from dataset_artifacts import preview_dataset
from sql_dataset_artifacts import materialize_sql_dataset, sql_artifact_notes


def test_manual_parquet_export_keeps_all_rows_across_cursor_batches(tmp_path):
    import ast
    import asyncio
    from pathlib import Path
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    function = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                    and node.name == 'execute_db_sql')
    function.decorator_list = []
    rows = [('001', Decimal('12345678901234567890.1234'))] * 8205
    class Result:
        returns_rows = True
        def __init__(self): self.position = 0
        def keys(self): return ['code', 'amount']
        def fetchmany(self, size):
            batch = rows[self.position:self.position + size]
            self.position += len(batch)
            return batch
    class Engine:
        def connect(self): return self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def execute(self, sql): return Result()
        def dispose(self): pass
    context = {'Path': Path, 'Body': lambda x: x, '_validate_readonly_sql': lambda sql: sql,
               'normalize_db_type': lambda name: name, 'get_db_protocol_type': lambda name: name,
               '_normalize_sql_for_dialect': lambda sql, dialect: (sql, []),
               'build_db_engine': lambda *args: Engine(), 'text': lambda sql: sql,
               'get_session_workspace': lambda *args: str(tmp_path),
               'format_db_error': lambda error, kind: str(error)}
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<manual-sql>', 'exec'), context)
    result = asyncio.run(context['execute_db_sql']({'db_type': 'postgresql', 'sql': 'select * from t',
                        'format': 'parquet', 'dataset_name': 'dataset', 'max_rows': 20}))
    assert result['success'], result
    assert result['row_count'] == 8205
    assert preview_dataset(tmp_path / 'dataset.parquet')['rows'][0]['amount'] == '12345678901234567890.1234'


def test_native_sql_values_and_safe_provenance(tmp_path):
    result = materialize_sql_dataset([('001', Decimal('1.230'))], ['code', 'money'],
        tmp_path / 'sql.parquet', source_id='db1', dialect='maxcompute',
        sql='select secret_column from t', truncated=True)
    assert result['output_path'].endswith('.parquet')
    assert preview_dataset(result['output_path'])['rows'][0]['money'] == '1.230'
    assert 'secret_column' not in open(result['metadata_path']).read()
    assert '[CSV Compatibility]' in sql_artifact_notes(result)


def test_unsupported_type_keeps_legacy_query_working(tmp_path):
    import uuid
    result = materialize_sql_dataset([(uuid.uuid4(),)], ['id'], tmp_path / 'sql.parquet',
        source_id='db', dialect='postgresql', sql='select id', truncated=False)
    assert result['output_path'].endswith('.csv')
    assert result['parquet_path'] is None
    assert '[Dataset Warning]' in sql_artifact_notes(result)


def test_maxcompute_executor_publishes_parquet_primary(tmp_path):
    import ast
    import re
    import time
    from datetime import datetime
    from pathlib import Path
    from types import SimpleNamespace
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == '_execute_sql_maxcompute')
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), function], type_ignores=[])
    context = {'Path': Path, 're': re, 'time_module': time, 'datetime': datetime,
               '_build_maxcompute_client': lambda config: object(), 'uniquify_path': lambda path: path,
               '_truncate_history_text': lambda text, limit: text[:limit],
               '_maxcompute_read_rows': lambda *args: SimpleNamespace(columns=['code', 'amount'],
                   rows=[{'code':'001', 'amount':Decimal('0.120')}], truncated=False,
                   reader_mode='result', tunnel_fallback=True)}
    exec(compile(ast.fix_missing_locations(module), '<executor-test>', 'exec'), context)
    output = context['_execute_sql_maxcompute']('select x', str(tmp_path), {'id':'db','config':{}})
    assert '[SQL OK]' in output
    assert re.search(r'\[SQL Output\] generated/[^\n]+\.parquet', output)
    assert '[CSV Compatibility]' in output
    dataset = next((tmp_path / 'generated').glob('*.parquet'))
    assert preview_dataset(dataset)['rows'] == [{'code':'001', 'amount':'0.120'}]


def test_postgresql_executor_avoids_dataframe_numeric_coercion(tmp_path):
    import ast
    import re
    import time
    from datetime import datetime
    from pathlib import Path
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == 'execute_sql_safe')
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), function], type_ignores=[])
    class Result:
        returns_rows = True
        def keys(self):
            return ['code', 'amount']
        def fetchmany(self, count):
            return [('001', Decimal('12345678901234567890.0123'))]
    class Engine:
        def connect(self):
            return self
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def execute(self, sql):
            return Result()
        def dispose(self):
            pass
    context = {'Path':Path, 're':re, 'time_module':time, 'datetime':datetime,
               'normalize_db_type':lambda value:value, 'get_db_protocol_type':lambda value:value,
               'build_db_engine':lambda *args:Engine(), 'text':lambda value:value,
               '_parse_readonly_sql_statements':lambda sql, **kwargs:[sql],
               '_normalize_sql_for_dialect':lambda sql, dialect:(sql, []),
               'uniquify_path':lambda path:path, '_truncate_history_text':lambda value, limit:value[:limit]}
    exec(compile(ast.fix_missing_locations(module), '<postgres-test>', 'exec'), context)
    output = context['execute_sql_safe']('select x', str(tmp_path), {'id':'db','db_type':'postgresql'})
    assert '[SQL OK]' in output
    dataset = next((tmp_path / 'generated').glob('*.parquet'))
    assert preview_dataset(dataset)['rows'][0]['amount'] == '12345678901234567890.0123'
