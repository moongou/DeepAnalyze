"""Stateless cross-application composition never creates a tactic store."""
import asyncio
import copy
import json
import threading
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from tactics.routes import create_tactics_router, TacticsBodyLimitMiddleware
from tactics.learning import FINAL_FIELDS


def payload():
    return {'title': '以案打案：价格核验', 'instructions': '保留合理商业解释',
            'sources': [{'id': 'case-1', 'title': '历史行政案件',
                         'reference': 'https://example.gov.cn/case/1',
                         'content': '申报价格与付款金额存在差异；需核查币种与交易条件。',
                         'verification': '未核验', 'kind': 'case'}]}


def output(reference='case-1'):
    return json.dumps({key: '确认口径、合理解释与待补真实数据。 [source:' + reference + ' 原文]'
                       for key in FINAL_FIELDS}, ensure_ascii=False)


def client_for(tmp_path, generate=None):
    app = FastAPI()
    def forbidden_store(owner):
        raise AssertionError('compose must not initialize or read a tactic store')
    app.include_router(create_tactics_router(lambda request: request.headers.get('x-user'),
                                           forbidden_store, generate or (lambda *_: output())))
    app.add_middleware(TacticsBodyLimitMiddleware)
    return TestClient(app)


def test_compose_requires_auth_and_returns_draft_without_any_store(tmp_path):
    calls = []
    def model(owner, system, prompt):
        calls.append((owner, system, prompt))
        return output()
    data = payload()
    original = copy.deepcopy(data)
    with client_for(tmp_path, model) as client:
        assert client.post('/api/tactics/compose', json=data).status_code == 401
        response = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=data)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['status'] == 'draft' and result['persistence'] == 'none'
    assert result['checks'] == {'sections': True, 'references': True}
    assert result['source_ids'] == ['case-1'] and result['warnings']
    assert '反证与合理解释' in result['content'] and '[source:case-1 原文]' in result['content']
    assert calls[0][0] == 'alice' and '不执行' in calls[0][1]
    for constraint in ('CSV', '授权数据库总体', '正常对照', '监管场所', '运输工具', '报关代理', '行为证据', '现时目标'):
        assert constraint in calls[0][1]
    assert '未核验' in calls[0][2] and 'kind' in calls[0][2]
    assert data == original and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('change', [
    {'title': ' '}, {'username': 'bob'}, {'sources': []},
    {'sources': [payload()['sources'][0]] * 2},
    {'sources': [{**payload()['sources'][0], 'id': 'bad] ID'}]},
    {'sources': [{**payload()['sources'][0], 'content': 'x' * 100001}]},
    {'sources': [{**payload()['sources'][0], 'kind': 'business-row'}]},
    {'sources': [{**payload()['sources'][0], 'kind': 'knowledge'}]},
    {'base_content': 'x' * 60001}, {'instructions': 'x' * 8001},
])
def test_compose_rejects_invalid_payloads_before_model(tmp_path, change):
    def forbidden_model(*_):
        raise AssertionError('invalid request must not call the model')
    with client_for(tmp_path, forbidden_model) as client:
        response = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json={**payload(), **change})
    assert response.status_code in (400, 422), response.text


def test_compose_limits_total_material_and_declared_request_bytes(tmp_path):
    sources = [{**payload()['sources'][0], 'id': str(index), 'content': 'x' * 100000}
               for index in range(3)]
    with client_for(tmp_path) as client:
        headers = {'x-user': 'alice'}
        assert client.post('/api/tactics/compose', headers=headers, json={**payload(), 'sources': sources}).status_code == 422
        assert client.post('/api/tactics/compose', headers={**headers, 'content-length': str(600 * 1024 + 1)}, content=b'{}').status_code == 413


@pytest.mark.parametrize('answer', ['not json', '{}', output('invented'), output().replace('[source:case-1 原文]', '')])
def test_compose_rejects_bad_structure_and_fabricated_or_missing_citations(tmp_path, answer):
    with client_for(tmp_path, lambda *_: answer) as client:
        response = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload())
    assert response.status_code == 400, response.text


def test_compose_model_failure_is_explicit_and_not_retried(tmp_path):
    calls = []
    def fail(*_):
        calls.append(1)
        raise RuntimeError('sensitive model credentials')
    with client_for(tmp_path, fail) as client:
        response = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload())
    assert response.status_code == 502 and 'sensitive' not in response.text
    assert calls == [1]


def test_compose_rate_limit_is_scoped_per_account(tmp_path):
    with client_for(tmp_path) as client:
        for _ in range(4):
            assert client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload()).status_code == 200
        assert client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload()).status_code == 429
        assert client.post('/api/tactics/compose', headers={'x-user': 'bob'}, json=payload()).status_code == 200


def test_compose_separates_knowledge_and_base_draft_without_claiming_database_access(tmp_path):
    captured = []
    def model(owner, system, prompt):
        captured.append((system, prompt))
        return output()
    data = {**payload(), 'base_content': '旧版战法：按规格分层比较。',
            'sources': [*payload()['sources'], {**payload()['sources'][0], 'id': 'knowledge-1',
                        'title': '字段解释', 'kind': 'knowledge', 'content': '金额字段按原币计量。'}]}
    with client_for(tmp_path, model) as client:
        response = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=data)
    assert response.status_code == 200, response.text
    assert '旧版战法' in captured[0][1] and 'knowledge' in captured[0][1]
    assert 'Data2knowledge' in captured[0][0] and '实际数据' in captured[0][0]
    assert any('knowledge-1' in warning for warning in response.json()['warnings'])


def test_compose_same_account_concurrency_is_rejected(tmp_path):
    started, release = threading.Event(), threading.Event()
    def slow(*_):
        started.set()
        release.wait(3)
        return output()
    with client_for(tmp_path, slow) as client:
        responses = []
        worker = threading.Thread(target=lambda: responses.append(client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload())))
        worker.start()
        assert started.wait(2)
        response = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload())
        release.set()
        worker.join(4)
        assert response.status_code == 429 and responses[0].status_code == 200


@pytest.mark.parametrize('answer', [None, 'x' * 60001, json.dumps({key: '太短' for key in FINAL_FIELDS})])
def test_compose_rejects_empty_large_or_incomplete_model_content(tmp_path, answer):
    with client_for(tmp_path, lambda *_: answer) as client:
        assert client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload()).status_code == 400


def test_compose_accepts_fenced_json_and_bounds_streamed_request(tmp_path):
    with client_for(tmp_path, lambda *_: '```json\n'+output()+'\n```') as client:
        headers = {'x-user': 'alice'}
        assert client.post('/api/tactics/compose', headers=headers, json=payload()).status_code == 200
        response = client.post('/api/tactics/compose', headers={**headers, 'content-type': 'application/json'},
                               content=(b'x' * 320000 for _ in range(2)))
        assert response.status_code in (400, 413)


def test_compose_timeout_keeps_capacity_until_model_finishes(tmp_path, monkeypatch):
    from tactics import compose_routes
    monkeypatch.setattr(compose_routes, 'COMPOSE_HTTP_TIMEOUT', .01)
    started, release = threading.Event(), threading.Event()
    def slow(*_):
        started.set()
        release.wait(1)
        return output()
    with client_for(tmp_path, slow) as client:
        first = client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload())
        assert started.is_set() and first.status_code == 504
        assert client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload()).status_code == 429
        release.set()


def test_compose_global_concurrency_is_limited_to_two_accounts(tmp_path):
    import time
    release = threading.Event()
    begun = []
    def slow(owner, *_):
        begun.append(owner)
        release.wait(2)
        return output()
    with client_for(tmp_path, slow) as client:
        workers = [threading.Thread(target=lambda user=user: client.post('/api/tactics/compose', headers={'x-user': user}, json=payload()))
                   for user in ('alice', 'bob')]
        for worker in workers:
            worker.start()
        for _ in range(50):
            if len(begun) == 2:
                break
            time.sleep(.01)
        assert len(begun) == 2
        assert client.post('/api/tactics/compose', headers={'x-user': 'charlie'}, json=payload()).status_code == 429
        release.set()
        for worker in workers:
            worker.join(3)


def test_compose_checks_invalid_anchor_and_output_with_index_over_limit(tmp_path):
    with client_for(tmp_path, lambda *_: output().replace('原文]', '虚构页码]')) as client:
        assert client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload()).status_code == 400
    sections = {key: '口径检查、合理解释与实际数据验证。 [source:case-1 原文]' for key in FINAL_FIELDS}
    raw = json.dumps(sections, ensure_ascii=False)
    sections['applicability'] += 'x' * (59950 - len(raw))
    with client_for(tmp_path, lambda *_: json.dumps(sections, ensure_ascii=False)) as client:
        assert client.post('/api/tactics/compose', headers={'x-user': 'alice'}, json=payload()).status_code == 400
