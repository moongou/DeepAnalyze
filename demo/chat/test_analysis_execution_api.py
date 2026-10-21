import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from analysis_execution_api import create_analysis_execution_router, MAX_FORMAT_BODY_BYTES


class Store:
    def __init__(self):
        self.calls = ()

    def load(self, owner, session):
        self.calls = (*self.calls, (owner, session))
        return None


def client_for(owner='alice', formatter=None):
    store = Store()
    app = FastAPI()
    app.include_router(create_analysis_execution_router(
        lambda request: owner, store,
        formatter=formatter or (lambda code: {'formatted_code': code, 'status': 'unchanged'}),
    ))
    return TestClient(app), store


def test_authentication_precedes_ledger_storage_and_formatting():
    client, store = client_for(None, lambda _: pytest.fail('must not format anonymously'))
    assert client.get('/v1/task-execution?session_id=s').status_code == 401
    assert client.post('/v1/code/format', json={'code': 'x=1'}).status_code == 401
    assert store.calls == ()


def test_ledger_uses_token_owner_and_old_history_is_untracked():
    client, store = client_for()
    response = client.get('/v1/task-execution?session_id=session_1')
    assert response.status_code == 200
    assert response.json() == {'ledger': None}
    assert store.calls == (('alice', 'session_1'),)
    assert client.get('/v1/task-execution?session_id=session_1&username=bob').status_code == 400
    assert client.get('/v1/task-execution?session_id=../bob').status_code == 400


def test_formatter_validates_input_and_never_accepts_execution_options():
    client, _ = client_for(formatter=lambda code: {'formatted_code': 'x = 1\n', 'status': 'formatted'})
    response = client.post('/v1/code/format', json={'code': 'x=1', 'language': 'python'})
    assert response.status_code == 200
    assert response.json()['formatted_code'] == 'x = 1\n'
    assert response.headers['cache-control'] == 'no-store'
    for body in ({'code': 1}, {'code': 'x', 'execute': True}, {'code': 'x', 'language': 'sh'}):
        assert client.post('/v1/code/format', json=body).status_code == 422


def test_format_body_limit_and_request_rate_are_bounded():
    client, _ = client_for()
    assert client.post('/v1/code/format', content=b'x' * (MAX_FORMAT_BODY_BYTES + 1)).status_code == 413
    responses = [client.post('/v1/code/format', json={'code': 'x=1'}) for _ in range(65)]
    assert responses[-1].status_code == 429


def test_storage_failures_do_not_expose_internal_paths():
    client, store = client_for()
    store.load = lambda *_: (_ for _ in ()).throw(OSError('/private/configs/secret'))
    response = client.get('/v1/task-execution?session_id=s')
    assert response.status_code == 503
    assert '/private' not in response.text


def test_formatter_rejects_unpaired_unicode_before_response_encoding():
    client, _ = client_for()
    response = client.post('/v1/code/format', content=b'{"code":"\\ud800"}', headers={'Content-Type': 'application/json'})
    assert response.status_code == 422


def test_cancel_requires_expected_run_and_cannot_cancel_a_newer_run(tmp_path):
    from task_execution import TaskExecutionStore
    store = TaskExecutionStore(tmp_path)
    store.create('alice', 's', {'tasks': [{'id': 't', 'name': '核验'}]}, 'new-run')
    app = FastAPI()
    app.include_router(create_analysis_execution_router(lambda _: 'alice', store))
    client = TestClient(app)
    assert client.post('/v1/task-execution/cancel', json={'session_id': 's', 'run_id': 'old-run'}).status_code == 409
    assert store.load('alice', 's')['run_status'] == 'active'
    assert client.post('/v1/task-execution/cancel', json={'session_id': 's', 'run_id': 'new-run'}).status_code == 200
    assert store.load('alice', 's')['run_status'] == 'cancelled'
