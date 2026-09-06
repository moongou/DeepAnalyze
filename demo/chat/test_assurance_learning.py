"""Approval, attribution and feedback regression tests."""
from datetime import datetime, timedelta, timezone
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from analysis_assurance.learning import Candidate, LearningStore, build_learning_context
from analysis_assurance.learning_api import create_learning_router


def candidate(**kw):
    return Candidate(**{'kind': 'semantic', 'title': '进口金额', 'content': '按实际申报金额汇总，单位人民币元',
        'source_ids': ['db1'], 'provenance': ['manual:dictionary-v1'],
        'positive_examples': ['同币种金额求和'], 'negative_examples': ['不同币种直接相加'],
        'boundary_examples': ['空金额标记缺失'], **kw})


def approved(store, value=None):
    row = store.propose(value or candidate(), 'alice')
    row = store.transition(row['id'], 'validated', 'alice', 'reviewer', row['version'], '核对原始字典及三类例子')
    return store.transition(row['id'], 'approved', 'alice', 'reviewer', row['version'], '业务审核通过')


def test_pending_never_injected_and_approved_scoped(tmp_path):
    store = LearningStore(tmp_path)
    store.propose(candidate(), 'alice')
    assert not store.approved(['db1'])
    row = approved(store)
    assert store.approved(['db1'])[0]['id'] == row['id']
    assert not store.approved(['db2'])
    assert '进口金额' in build_learning_context(tmp_path, ['db1'])


def test_version_history_and_revoke(tmp_path):
    store = LearningStore(tmp_path)
    row = approved(store)
    with pytest.raises(ValueError):
        store.transition(row['id'], 'revoked', 'alice', 'reviewer', 1, '旧版本')
    revoked = store.transition(row['id'], 'revoked', 'alice', 'reviewer', row['version'], '原始口径撤销')
    assert revoked['version'] == 4
    assert len(store.history(row['id'])) == 4
    assert not store.approved(['db1'])
    with pytest.raises(ValueError):
        store.transition(row['id'], 'approved', 'alice', 'reviewer', 4, '不能复活旧版本')


def test_approval_requires_roles_and_validation(tmp_path):
    store = LearningStore(tmp_path)
    row = store.propose(candidate(), 'alice')
    with pytest.raises(PermissionError):
        store.transition(row['id'], 'validated', 'alice', 'user', 1, '任意提交')
    with pytest.raises(ValueError):
        store.transition(row['id'], 'approved', 'alice', 'reviewer', 1, '跳过验证')
    skill = store.propose(candidate(kind='skill'), 'alice')
    with pytest.raises(PermissionError):
        store.transition(skill['id'], 'validated', 'alice', 'reviewer', 1, '无管理员权限')
    with pytest.raises(ValueError):
        store.transition(skill['id'], 'validated', 'alice', 'admin', 1, '缺权限声明与测试证据')


def test_future_expired_and_unscoped_not_injected(tmp_path):
    now = datetime.now(timezone.utc)
    store = LearningStore(tmp_path)
    approved(store, candidate(valid_from=now + timedelta(days=1)))
    approved(store, candidate(valid_until=now - timedelta(days=1)))
    row = store.propose(candidate(source_ids=[]), 'alice')
    with pytest.raises(ValueError):
        store.transition(row['id'], 'validated', 'alice', 'reviewer', 1, '需确定归属')
    assert not store.approved(['db1'])


def test_feedback_does_not_infer_negative_label(tmp_path):
    from analysis_assurance.learning import Feedback
    store = LearningStore(tmp_path)
    for status in ('confirmed_issue', 'excluded', 'inconclusive', 'unreviewed'):
        item = store.feedback(Feedback(object_ref='case:001', outcome=status, note='人工回流'), 'alice')
        assert item['outcome'] == status
        assert 'label' not in item
    with pytest.raises(ValueError):
        Feedback(object_ref='case:001', outcome='unknown')


def test_preference_allowlist_and_priority(tmp_path):
    from analysis_assurance.learning import Preference
    store = LearningStore(tmp_path)
    store.set_preference(Preference(key='language', value='zh-CN'), 'alice')
    assert store.preferences()[0]['value'] == 'zh-CN'
    assert '当前指令优先' in build_learning_context(tmp_path, ['db1'])
    with pytest.raises(ValueError):
        Preference(key='risk_rule', value='all safe')
    assert store.delete_preference('language')
    assert not store.preferences()


def test_api_auth_scope_and_role(tmp_path):
    app = FastAPI()
    def user(request):
        token = request.headers.get('authorization')
        if token not in ('alice', 'bob'):
            raise HTTPException(401, 'unauthorized')
        return token
    app.include_router(create_learning_router(lambda name: tmp_path / name, user, lambda name: 'reviewer' if name == 'alice' else 'user'))
    client = TestClient(app)
    prefix = '/api/analysis-learning'
    assert client.get(prefix + '/candidates').status_code == 401
    response = client.post(prefix + '/candidates', headers={'authorization':'alice'}, json=candidate().model_dump(mode='json'))
    assert response.status_code == 200
    row = response.json()['data']
    assert client.get(prefix + '/candidates', headers={'authorization':'bob'}).json()['data'] == []
    assert client.post(prefix + f"/candidates/{row['id']}/validate", headers={'authorization':'bob'}, json={'version':1,'reason':'验证'}).status_code == 404
    assert client.post(prefix + '/candidates', headers={'authorization':'alice'}, json={**candidate().model_dump(mode='json'), 'username':'bob'}).status_code == 422


def test_skill_approval_has_audit_and_never_auto_executes(tmp_path):
    store = LearningStore(tmp_path)
    row = store.propose(candidate(kind='skill', permissions=['readonly_sql'], validation_evidence=['test:units:passed']), 'alice')
    row = store.transition(row['id'], 'validated', 'alice', 'admin', 1, '测试均通过')
    row = store.transition(row['id'], 'approved', 'alice', 'admin', 2, '管理员发布')
    assert row['status'] == 'approved'
    assert not build_learning_context(tmp_path, ['db1'])
    row = store.transition(row['id'], 'revoked', 'alice', 'admin', 3, '撤销')
    replacement = store.propose(candidate(supersedes=row['id']), 'alice')
    assert replacement['supersedes'] == row['id']


def test_skill_replacement_requires_retiring_previous_version(tmp_path):
    store = LearningStore(tmp_path)
    original = approved(store)
    replacement = store.propose(candidate(supersedes=original['id']), 'alice')
    store.transition(replacement['id'], 'validated', 'alice', 'reviewer', 1, '重新验证')
    with pytest.raises(ValueError, match='先撤销'):
        store.transition(replacement['id'], 'approved', 'alice', 'reviewer', 2, '替代')
    assert len(store.history(replacement['id'])) == 2


def test_bad_time_or_incomplete_examples_cannot_validate(tmp_path):
    with pytest.raises(ValueError):
        candidate(valid_from=datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        candidate(valid_from='2026-02-01T00:00:00Z', valid_until='2026-01-01T00:00:00Z')
    store = LearningStore(tmp_path)
    row = store.propose(candidate(negative_examples=[]), 'alice')
    with pytest.raises(ValueError):
        store.transition(row['id'], 'validated', 'alice', 'reviewer', 1, '检查')
    with pytest.raises(ValueError):
        store.transition(row['id'], 'revoked', 'alice', 'reviewer', 1, '')


def test_multisource_knowledge_requires_all_sources_and_context_budget(tmp_path):
    store = LearningStore(tmp_path)
    approved(store, candidate(source_ids=['db1','db2']))
    assert not store.approved(['db1'])
    assert store.approved(['db1','db2'], '进口')
    assert not store.approved(['db1','db2'], '无关')
    assert build_learning_context(tmp_path, ['db1','db2'], limit=10) == ''


def test_api_all_routes_and_permissions(tmp_path):
    async def user(request):
        return 'alice'
    async def role(name):
        return 'reviewer'
    app = FastAPI()
    app.include_router(create_learning_router(lambda name: tmp_path/name, user, role))
    client = TestClient(app)
    p = '/api/analysis-learning'
    assert client.get(p+'/capabilities').json()['data']['can_review_business']
    row = client.post(p+'/candidates', json=candidate().model_dump(mode='json')).json()['data']
    identifier = row['id']
    assert client.post(p+f'/candidates/{identifier}/approve', json={'version':1,'reason':'skip'}).status_code == 409
    for target, version in [('validate',1), ('approve',2)]:
        assert client.post(p+f'/candidates/{identifier}/{target}', json={'version':version,'reason':'审核依据'}).status_code == 200
    assert client.get(p+'/semantic?source_id=db1').json()['data']
    assert len(client.get(p+f'/candidates/{identifier}/history').json()['data']) == 3
    assert client.post(p+f'/candidates/{identifier}/revoke', json={'version':3,'reason':'撤销'}).status_code == 200
    assert not client.get(p+'/semantic?source_id=db1').json()['data']
    assert client.post(p+'/feedback', json={'object_ref':'case001','outcome':'unreviewed','note':'待查'}).status_code == 200
    assert client.get(p+'/feedback').json()['data'][0]['outcome'] == 'unreviewed'
    assert client.put(p+'/preferences', json={'key':'detail_level','value':'detailed'}).status_code == 200
    assert client.get(p+'/preferences').json()['data']
    assert client.delete(p+'/preferences/detail_level').json()['data']
    assert not client.get(p+'/preferences').json()['data']


def test_api_rate_limits_and_denies_regular_users(tmp_path):
    app = FastAPI()
    app.include_router(create_learning_router(lambda name: tmp_path/name, lambda request:'alice', lambda name:'user'))
    client = TestClient(app)
    p = '/api/analysis-learning'
    row = client.post(p+'/candidates', json=candidate().model_dump(mode='json')).json()['data']
    assert client.post(p+f"/candidates/{row['id']}/validate", json={'version':1,'reason':'unauthorized'}).status_code == 403
    responses = [client.get(p+'/capabilities') for _ in range(121)]
    assert responses[-1].status_code == 429
