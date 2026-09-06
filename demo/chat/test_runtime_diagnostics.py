from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient

from runtime_diagnostics import collect_diagnostics, create_runtime_diagnostics_router


def test_diagnostics_do_not_expose_paths_or_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPANALYZE_DEFAULT_MODEL_API_KEY', 'do-not-expose')
    monkeypatch.setenv('DEEPANALYZE_OFFLINE', '1')
    result = collect_diagnostics(tmp_path, version='2.test')
    assert result['version'] == '2.test'
    assert result['offline'] is True
    assert str(tmp_path) not in str(result)
    assert 'do-not-expose' not in str(result)
    assert any(check['name'] == '工作区写入' and check['status'] == 'ok' for check in result['checks'])
    assert not list(tmp_path.iterdir())


def test_api_requires_authentication_before_accessing_storage(tmp_path):
    app = FastAPI()
    app.include_router(create_runtime_diagnostics_router(
        lambda user: (_ for _ in ()).throw(AssertionError('must not resolve storage')),
        lambda request: None,
    ))
    assert TestClient(app).get('/v1/runtime-diagnostics').status_code == 401


def test_api_is_rate_limited(tmp_path):
    app = FastAPI()
    app.include_router(create_runtime_diagnostics_router(lambda user: tmp_path, lambda request: 'alice'))
    client = TestClient(app)
    assert all(client.get('/v1/runtime-diagnostics').status_code == 200 for _ in range(10))
    assert client.get('/v1/runtime-diagnostics').status_code == 429
