"""Authority, provenance, matching and authenticated browsing regressions."""
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from confirmed_dictionary import DictionaryStore, fuse_tables
from confirmed_dictionary_api import create_router
from confirmed_dictionary_sources import available_snapshots


def snapshot(source='a', names=('base_data.orders',)):
    return {'source_id': source, 'source_label': source, 'refreshed_at': '2026-09-08',
            'tables': [{'name': name, 'comment': '交易表', 'columns': [
                {'name': 'code', 'type': 'VARCHAR(12)', 'length': 12, 'comment': '正式备注'},
                {'name': 'amount', 'type': 'DECIMAL(20,4)'}]} for name in names]}


def entry(table='orders', field='code', **changes):
    return {'table_name': table, 'field_name': field, 'data_type': 'FLOAT',
            'description': '监管代码', 'code_values': '001=一般贸易', 'text': '字段中文名: 监管代码',
            'filename': '业务.xlsx', 'sheet_name': '说明', 'row_number': 3,
            'namespace': '业务', 'source_path': '业务.xlsx', 'confidence': 'explicit', **changes}


def test_physical_names_types_lengths_and_missing_fields_are_authoritative():
    rows = fuse_tables(snapshot(), [entry(), entry(field='invented')])
    code = next(row for row in rows if row['field_name'] == 'code')
    assert (code['table_name'], code['data_type'], code['data_length']) == ('base_data.orders', 'VARCHAR(12)', '12')
    assert code['code_values'] == '001=一般贸易'
    assert code['chinese_name'] == '监管代码'
    assert code['provenance'][0]['row_number'] == 3
    assert all(row['field_name'] != 'invented' for row in rows)
    assert code['db_comment'] == '正式备注'


def test_only_exact_or_unique_omitted_qualifier_match():
    rows = fuse_tables(snapshot(names=('a.orders', 'b.orders', 'a.orders_extra')), [entry()])
    assert not any(row['code_values'] for row in rows)
    exact = fuse_tables(snapshot(names=('a.orders', 'b.orders')), [entry(table='a.orders')])
    assert next(row for row in exact if row['table_name'] == 'a.orders' and row['field_name'] == 'code')['code_values']
    assert not next(row for row in exact if row['table_name'] == 'b.orders' and row['field_name'] == 'code')['code_values']


def test_qualified_offline_name_never_crosses_schema_and_conflicts_are_explicit():
    assert not any(row['code_values'] for row in fuse_tables(snapshot(), [entry(table='other.orders')]))
    rows = fuse_tables(snapshot(), [entry(), entry(description='税种代码', filename='另一个.xlsx')])
    code = next(row for row in rows if row['field_name'] == 'code')
    assert code['conflicts'][0]['field'] == 'description'
    assert set(code['conflicts'][0]['values']) == {'监管代码', '税种代码'}
    assert len(code['provenance']) == 2


def test_index_search_exact_contains_scoped_pagination_and_source_isolation(tmp_path):
    store = DictionaryStore(tmp_path)
    store.rebuild(snapshot(), [entry()])
    store.rebuild(snapshot('b'), [entry(description='另一个数据源')])
    found = store.fields('a', 'base_data.orders', q='001', field='code_values')
    assert found['total'] == 1
    assert store.fields('a', 'base_data.orders', q='code', field='field_name', match='exact')['total'] == 1
    assert store.fields('a', 'base_data.orders', q='cod', field='field_name', match='exact')['total'] == 0
    assert store.fields('a', 'base_data.orders', q='另一个')['total'] == 0
    assert store.fields('a', 'base_data.orders', q='%')['total'] == 0
    assert store.tables('a', q='001')['items'][0]['matched_columns'] == 1
    assert len(store.fields('a', 'base_data.orders', limit=1)['items']) == 1
    assert store.fields('a', 'base_data.orders', offset=1, limit=1)['items'][0]['field_name'] == 'code'
    with pytest.raises(ValueError):
        store.tables('a', field='name); DROP TABLE entries;--')


def test_context_uses_only_selected_sources_and_discloses_conflicts(tmp_path):
    store = DictionaryStore(tmp_path)
    store.rebuild(snapshot(), [entry(), entry(description='税种代码')])
    assert store.context(['unknown'], '监管') == ''
    context = store.context(['a'], '监管')
    assert 'base_data.orders.code' in context and 'VARCHAR(12)' in context
    assert '冲突' in context and '001' in context
    assert store.context([], '监管') == ''


def test_legacy_snapshot_requires_unique_connection_identity(tmp_path):
    (tmp_path / 'current_database_knowledge.json').write_text(json.dumps({**snapshot(), 'source_id': '', 'project': 'p', 'endpoint': 'https://inner'}))
    connections = {'connections': [{'id': 'one', 'dbType': 'maxcompute', 'config': {'database': 'p', 'endpoint': 'https://inner'}}]}
    (tmp_path / 'database_connections.json').write_text(json.dumps(connections))
    assert available_snapshots(tmp_path)[0]['source_id'] == 'one'
    (tmp_path / 'database_connections.json').write_text(json.dumps({'connections': [*connections['connections'], {**connections['connections'][0], 'id': 'two'}]}))
    assert available_snapshots(tmp_path) == []


def test_api_authentication_search_validation_and_owner_isolation(tmp_path):
    def prepare(owner):
        root = tmp_path / owner
        root.mkdir(exist_ok=True)
        (root / 'current_database_knowledge.json').write_text(json.dumps(snapshot(owner)))
        (root / 'database_connections.json').write_text(json.dumps({'connections': [{'id': owner}]}))
        return root
    prepare('alice'); prepare('bob')
    app = FastAPI()
    app.include_router(create_router(lambda owner: tmp_path / owner,
                                    lambda request: request.headers.get('x-user')))
    client = TestClient(app)
    assert client.get('/api/confirmed-dictionary/sources').status_code == 401
    headers = {'x-user': 'alice'}
    assert client.get('/api/confirmed-dictionary/sources', headers=headers).json()['sources'][0]['source_id'] == 'alice'
    assert client.get('/api/confirmed-dictionary/tables?source_id=bob', headers=headers).status_code == 404
    assert client.get('/api/confirmed-dictionary/tables?source_id=alice&field=bad', headers=headers).status_code == 422
    response = client.get('/api/confirmed-dictionary/fields?source_id=alice&table_name=base_data.orders', headers=headers)
    assert response.status_code == 200 and response.json()['total'] == 2
    assert client.post('/api/confirmed-dictionary/rebuild', headers=headers, json={'source_id': 'alice', 'username': 'bob'}).status_code == 422


def test_real_excel_parser_fuses_chinese_names_and_code_values(tmp_path):
    from openpyxl import Workbook
    from business_knowledge.store import KnowledgeStore
    from confirmed_dictionary_sources import offline_entries
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(['表名：orders', '表中文名：进口申报'])
    sheet.append(['字段名', '中文名称', '字段类型', '字段定义', '代码枚举'])
    sheet.append(['code', '监管代码', 'FLOAT', '对应监管方式', '001=一般贸易'])
    path = tmp_path / '资料.xlsx'
    workbook.save(path)
    workbook.close()
    KnowledgeStore(tmp_path / 'business_knowledge').ingest_file(path)
    rows = fuse_tables(snapshot(), offline_entries(tmp_path))
    code = next(row for row in rows if row['field_name'] == 'code')
    table = next(row for row in rows if not row['field_name'])
    assert code['chinese_name'] == '监管代码'
    assert table['chinese_name'] == '进口申报'
    assert code['data_type'] == 'VARCHAR(12)'
    assert '对应监管方式' in code['description']


def test_postgres_full_sync_snapshot_is_authoritative_and_refresh_invalidates(tmp_path):
    from business_knowledge.store import KnowledgeStore
    from confirmed_dictionary_sources import ensure_dictionary
    (tmp_path / 'database_connections.json').write_text(json.dumps({'connections': [{'id': 'pg', 'label': '内网PG'}]}))
    knowledge = KnowledgeStore(tmp_path / 'business_knowledge')
    knowledge.sync_database_snapshot('pg', '内网PG', snapshot()['tables'], 1, 1)
    store, selected = ensure_dictionary(tmp_path, 'pg')
    assert selected['authority'] == 'database_full_sync'
    assert store.fields('pg', 'base_data.orders', q='12', field='data_length', match='exact')['total'] == 1
    first_revision = store.revision('pg')
    knowledge.sync_database_snapshot('pg', '内网PG', [{'name': 'new.orders', 'columns': [{'name': 'id', 'type': 'BIGINT'}]}], 1, 1)
    store, selected = ensure_dictionary(tmp_path, 'pg')
    assert store.revision('pg') != first_revision
    assert store.fields('pg', 'base_data.orders')['total'] == 0
    assert store.tables('pg')['items'][0]['table_name'] == 'new.orders'


def test_api_rebuild_metadata_invalid_input_and_storage_failure(tmp_path):
    root = tmp_path / 'alice'
    root.mkdir()
    (root / 'database_connections.json').write_text(json.dumps({'connections': [{'id': 'a'}]}))
    (root / 'current_database_knowledge.json').write_text(json.dumps(snapshot()))
    app = FastAPI()
    app.include_router(create_router(lambda _: root, lambda request: 'alice'))
    client = TestClient(app)
    response = client.post('/api/confirmed-dictionary/rebuild', json={'source_id': 'a'})
    assert response.status_code == 200 and response.json()['source']['column_count'] == 2
    assert client.get('/api/confirmed-dictionary/tables?source_id=a').json()['total'] == 1
    assert client.get('/api/confirmed-dictionary/tables?source_id=a&limit=201').status_code == 422
    assert client.get('/api/confirmed-dictionary/fields?source_id=a&table_name=x&offset=-1').status_code == 422
    (root / 'current_database_knowledge.json').write_text('{invalid')
    assert client.get('/api/confirmed-dictionary/sources').status_code == 503


def test_fts_fallback_exact_filters_and_path_checks(tmp_path, monkeypatch):
    store = DictionaryStore(tmp_path)
    store.rebuild(snapshot(), [entry()])
    monkeypatch.setattr(DictionaryStore, '_has_fts', staticmethod(lambda connection: False))
    assert store.tables('a', q='一般贸易')['total'] == 1
    assert store.tables('a', q='一般贸易', field='description')['total'] == 0
    assert store.fields('a', 'base_data.orders', q='VARCHAR(12)', match='exact')['total'] == 1
    with pytest.raises(ValueError):
        store.fields('a', 'base_data.orders', limit=0)
    assert DictionaryStore(tmp_path / 'empty').tables('a')['source'] == {}
    assert store.context(['a'], '不存在内容') == ''
    assert store.context(['a'], 'code', max_chars=1) == ''
    link_root = tmp_path / 'symlink'
    link_root.mkdir()
    (link_root / 'confirmed_dictionary.sqlite3').symlink_to(store.path)
    with pytest.raises(ValueError):
        DictionaryStore(link_root).revision('a')


def test_backend_dictionary_context_is_source_bound_without_legacy_fallback(tmp_path):
    import ast
    import logging
    from typing import List, Optional
    backend = ast.parse(Path(__file__).with_name('backend.py').read_text())
    targets = ('build_confirmed_data_dictionary_context', '_require_dictionary_owner')
    nodes = [node for node in backend.body if isinstance(node, ast.FunctionDef) and node.name in targets]
    namespace = {'Path': Path, 'List': List, 'Optional': Optional, 'logging': logging,
                 '_get_user_config_dir': lambda owner: str(tmp_path / owner), 'Request': object,
                 'get_current_user_from_token': lambda request: request,
                 '_dictionary_rate_limit': lambda owner, quota: None}
    from fastapi import HTTPException
    namespace['HTTPException'] = HTTPException
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<dictionary-functions>', 'exec'), namespace)
    owner = namespace['_require_dictionary_owner']
    assert owner('alice', 'alice') == 'alice'
    with pytest.raises(HTTPException) as forbidden:
        owner('alice', 'bob')
    assert forbidden.value.status_code == 403
    with pytest.raises(HTTPException):
        owner(None)
    context = namespace['build_confirmed_data_dictionary_context']
    assert context('alice', 'code', preferred_source_labels=['a']) == ''
    assert context('alice', 'code', preferred_source_ids=['missing']) == ''


def test_context_matches_chinese_words_at_any_sentence_position_and_preserves_messages(tmp_path):
    from confirmed_dictionary import attach_dictionary_context
    store = DictionaryStore(tmp_path)
    store.rebuild(snapshot(), [entry(description='企业进口风险')])
    assert 'base_data.orders.code' in store.context(['a'], '请分析企业情况')
    messages = [{'role': 'system', 'content': 'protocol'}, {'role': 'user', 'content': 'x' * 7000}]
    result = attach_dictionary_context(messages, '物理类型 VARCHAR(12)')
    assert result[-1]['content'].endswith('物理类型 VARCHAR(12)')
    assert messages[-1]['content'] == 'x' * 7000
    assert attach_dictionary_context(messages, '') is messages
    assert attach_dictionary_context([], 'reference') == []


def test_backend_current_context_includes_tuple_columns_and_per_source_identity(tmp_path, monkeypatch):
    import ast
    import logging
    from typing import List, Optional, Dict, Any, Tuple
    import confirmed_dictionary_sources
    original = snapshot('a')
    selected = {**original, 'tables': tuple({**table, 'columns': tuple(table['columns'])} for table in original['tables'])}
    monkeypatch.setattr(confirmed_dictionary_sources, 'available_snapshots', lambda root: [selected, snapshot('b')])
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == 'build_current_database_knowledge_context')
    namespace = {'Path': Path, 'List': List, 'Optional': Optional, 'Dict': Dict, 'Any': Any, 'Tuple': Tuple,
                 'logging': logging, '_get_user_config_dir': lambda owner: str(tmp_path),
                 '_tokenize_context_query': lambda text: [text], '_score_context_blob': lambda blob, tokens: 1,
                 'trim_text_for_budget': lambda text, max_chars: text[:max_chars]}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<current-context>', 'exec'), namespace)
    build = namespace['build_current_database_knowledge_context']
    result = build('alice', 'code', preferred_source_ids=['a'])
    assert '[a] base_data.orders' in result and 'VARCHAR(12)' in result
    assert '[b]' not in result
    assert build('alice', 'code', preferred_source_ids=['absent']) == ''
    assert build('alice', 'code') == ''
