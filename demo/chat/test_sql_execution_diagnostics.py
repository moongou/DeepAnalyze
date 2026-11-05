"""SQL failures release local engines and provide bounded, actionable feedback."""
import ast
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


class SyntheticSqlError(Exception):
    def __init__(self, code, message, *, use_sqlstate=False):
        super().__init__(message)
        field = 'sqlstate' if use_sqlstate else 'pgcode'
        self.orig = SimpleNamespace(**{field: code}, diag=SimpleNamespace(message_primary=message))


class FakeEngine:
    def __init__(self, failure=None, connect_failure=None, dispose_failure=None):
        self.failure = failure
        self.connect_failure = connect_failure
        self.dispose_failure = dispose_failure
        self.dispose_count = 0
        self.statements = []
        self.closed = False

    def connect(self):
        if self.connect_failure:
            raise self.connect_failure
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def execute(self, statement):
        self.statements.append(statement)
        if statement.startswith('SET '):
            return None
        if self.failure:
            raise self.failure
        return SimpleNamespace(returns_rows=True, keys=lambda: ['value'], fetchmany=lambda _: [(1,)])

    def dispose(self):
        self.dispose_count += 1
        if self.dispose_failure:
            raise self.dispose_failure


def load_executor(engine, monkeypatch, *, dialect='postgresql'):
    source = ast.parse(Path(__file__).with_name('backend.py').read_text())
    wanted = {'execute_sql_safe', '_postgresql_sql_error_hint'}
    functions = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    module = ast.fix_missing_locations(ast.Module(body=[
        ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0),
        *functions,
    ], type_ignores=[]))
    monkeypatch.setitem(sys.modules, 'sql_dataset_artifacts', SimpleNamespace(
        materialize_sql_dataset=lambda rows, columns, path, **kwargs: {'output_path': str(path)},
        sql_artifact_notes=lambda artifact: ''))
    context = {'__name__': 'synthetic_sql_test', 'Path': Path, 're': re, 'logging': logging,
               'time_module': time, 'datetime': datetime, 'normalize_db_type': lambda value: value,
               'get_db_protocol_type': lambda value: dialect, 'build_db_engine': lambda *args: engine,
               'text': str, '_parse_readonly_sql_statements': lambda sql, **kwargs: [sql],
               '_normalize_sql_for_dialect': lambda sql, protocol: (sql, []),
               '_should_retry_sql_with_grouping_fix': lambda error: False,
               'uniquify_path': lambda path: path, '_truncate_history_text': lambda value, limit: value[:limit]}
    exec(compile(module, str(Path(__file__).with_name('backend.py')), 'exec'), context)
    return context['execute_sql_safe']


def test_sql_failure_closes_connection_and_disposes_engine(tmp_path, monkeypatch):
    engine = FakeEngine(failure=RuntimeError('synthetic query failure'))
    execute = load_executor(engine, monkeypatch)

    output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'postgresql'})

    assert output == '[SQL Error]: synthetic query failure'
    assert engine.closed and engine.dispose_count == 1
    assert not (tmp_path / 'generated').exists()


def test_connection_failure_still_disposes_created_engine(tmp_path, monkeypatch):
    engine = FakeEngine(connect_failure=RuntimeError('synthetic connection failure'))
    execute = load_executor(engine, monkeypatch)

    output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'postgresql'})

    assert output == '[SQL Error]: synthetic connection failure'
    assert engine.dispose_count == 1


def test_success_preserves_output_and_disposes_once(tmp_path, monkeypatch):
    engine = FakeEngine()
    execute = load_executor(engine, monkeypatch)

    output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'postgresql'})

    assert output.startswith('[SQL OK]') and '[SQL Output]' in output
    assert engine.closed and engine.dispose_count == 1


def test_disposal_error_does_not_hide_query_failure(tmp_path, monkeypatch, caplog):
    engine = FakeEngine(failure=RuntimeError('synthetic query failure'),
                        dispose_failure=RuntimeError('synthetic disposal failure'))
    execute = load_executor(engine, monkeypatch)

    with caplog.at_level(logging.WARNING):
        output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'postgresql'})

    assert output == '[SQL Error]: synthetic query failure'
    assert engine.dispose_count == 1 and 'disposal' in caplog.text.lower()


@pytest.mark.parametrize(('code', 'detail', 'expected'), [
    ('42702', 'column reference "declaration_no" is ambiguous', '表别名'),
    ('0A000', 'DISTINCT is not implemented for window functions', '窗口'),
    ('42803', 'column must appear in the GROUP BY clause', '分组'),
])
@pytest.mark.parametrize('use_sqlstate', [False, True])
def test_postgresql_known_errors_add_specific_safe_hint(tmp_path, monkeypatch, code, detail, expected, use_sqlstate):
    engine = FakeEngine(failure=SyntheticSqlError(code, detail, use_sqlstate=use_sqlstate))
    execute = load_executor(engine, monkeypatch)

    output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'postgresql'})

    assert output.startswith('[SQL Error]: ' + detail)
    assert '[SQL 修复提示]' in output and expected in output
    if code == '0A000':
        assert '全分区' in output and '窗口帧' in output and 'NULL' in output
    assert engine.statements[-1] == 'SELECT 1' and engine.dispose_count == 1


@pytest.mark.parametrize(('code', 'detail'), [
    ('0A000', 'some different unsupported feature'),
    ('42P01', 'relation does not exist'),
])
def test_other_sql_errors_do_not_receive_unrelated_advice(tmp_path, monkeypatch, code, detail):
    engine = FakeEngine(failure=SyntheticSqlError(code, detail))
    execute = load_executor(engine, monkeypatch)

    output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'postgresql'})

    assert output == '[SQL Error]: ' + detail
    assert engine.dispose_count == 1


def test_non_postgresql_errors_do_not_receive_postgresql_advice(tmp_path, monkeypatch):
    engine = FakeEngine(failure=SyntheticSqlError('42702', 'ambiguous column'))
    execute = load_executor(engine, monkeypatch, dialect='sqlite')

    output = execute('SELECT 1', str(tmp_path), {'id': 'fake', 'db_type': 'sqlite'})

    assert output == '[SQL Error]: ambiguous column'
    assert engine.dispose_count == 1


@pytest.mark.parametrize('mode', ['hub', 'maxcompute'])
@pytest.mark.parametrize('fails', [False, True])
def test_special_routes_do_not_create_local_sqlalchemy_engine(tmp_path, monkeypatch, mode, fails):
    calls = []
    engine = FakeEngine()
    execute = load_executor(engine, monkeypatch)
    execute.__globals__['build_db_engine'] = lambda *args: calls.append(args)
    def special_route(*args):
        if fails:
            raise RuntimeError('synthetic special route failure')
        return '[SQL OK] synthetic special route'

    execute.__globals__['_execute_sql_maxcompute'] = special_route
    monkeypatch.setitem(sys.modules, 'hub_sql_runtime', SimpleNamespace(
        execute_analysis=special_route))
    source = {'id': 'fake', 'db_type': 'maxcompute' if mode == 'maxcompute' else 'postgresql',
              'config': {'connection_mode': 'hub'} if mode == 'hub' else {}}

    output = execute('SELECT 1', str(tmp_path), source)

    assert output == ('[SQL Error]: synthetic special route failure' if fails else '[SQL OK] synthetic special route')
    assert calls == [] and engine.dispose_count == 0


@pytest.mark.parametrize(('query', 'expected'), [
    ('SELECT 1 AS answer', '[SQL OK]'),
    ('SELECT missing_column', '[SQL Error]'),
])
def test_temporary_sqlite_executes_and_disposes_engine(tmp_path, monkeypatch, query, expected):
    from sqlalchemy import create_engine, text

    engine = create_engine('sqlite:///:memory:')
    execute = load_executor(engine, monkeypatch, dialect='sqlite')
    execute.__globals__['text'] = text

    with patch.object(engine, 'dispose', wraps=engine.dispose) as dispose:
        output = execute(query, str(tmp_path), {'id': 'temporary', 'db_type': 'sqlite'})

    assert output.startswith(expected)
    dispose.assert_called_once_with()
