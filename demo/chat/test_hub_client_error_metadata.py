"""Hub failures preserve bounded diagnostic metadata without real network calls."""
import importlib.util
import io
import json
from pathlib import Path
from urllib.error import HTTPError

import pytest


CLIENT_PATH = Path(__file__).resolve().parents[2] / '.hub' / 'hub_client.py'
SPEC = importlib.util.spec_from_file_location('test_hub_client_sdk', CLIENT_PATH)
hub_client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hub_client)


@pytest.fixture
def client(tmp_path, monkeypatch):
    config = {'schema_version': 1, 'agent': {'agent_key': 'test'},
              'hub': {'base_url': 'http://127.0.0.1:8209', 'workspace_id': 'test'}}
    config_path = tmp_path / 'agent.json'
    config_path.write_text(json.dumps(config), encoding='utf-8')
    monkeypatch.delenv('HUB_BASE_URL', raising=False)
    monkeypatch.setenv('HUB_API_KEY', 'fake-token-that-must-not-appear')
    return hub_client.HubClient(config_path)


def reject(monkeypatch, body, headers=None):
    def fail(req, timeout):
        raise HTTPError(req.full_url, 502, 'Bad Gateway', headers or {}, io.BytesIO(body))
    monkeypatch.setattr(hub_client.request, 'urlopen', fail)


def test_structured_hub_timeout_keeps_original_text_status_code_and_trace(client, monkeypatch):
    reject(monkeypatch, json.dumps({'error_code': 'TIMEOUT', 'message': '资源请求超时，请稍后重试。',
                                   'trace_id': 'trace-abcd-0123'}).encode())
    with pytest.raises(RuntimeError) as caught:
        client.invoke('llm.chat', 'chat')
    failure = caught.value
    assert str(failure) == 'Hub HTTP 502: 资源请求超时，请稍后重试。'
    assert failure.status_code == 502
    assert failure.hub_error_code == 'TIMEOUT'
    assert failure.hub_trace_id == 'trace-abcd-0123'


@pytest.mark.parametrize('body', [b'not json', b'[]', b'null', b'42', b'{}'])
def test_bad_or_unstructured_http_errors_keep_status_and_never_crash(client, monkeypatch, body):
    reject(monkeypatch, body, {'X-Trace-Id': 'safe-header-trace'})
    with pytest.raises(RuntimeError) as caught:
        client.invoke('llm.chat', 'chat')
    assert str(caught.value) == 'Hub HTTP 502: Hub request rejected'
    assert caught.value.hub_error_code == ''
    assert caught.value.hub_trace_id == 'safe-header-trace'


def test_untrusted_diagnostics_and_credentials_are_not_exposed(client, monkeypatch):
    body = {'message': 'token=fake-token-that-must-not-appear',
            'error_code': 'TOKEN=SECRET', 'trace_id': 'token=SECRET'}
    reject(monkeypatch, json.dumps(body).encode(), {'X-Trace-Id': 'https://private/?token=SECRET'})
    with pytest.raises(RuntimeError) as caught:
        client.invoke('llm.chat', 'chat')
    assert 'SECRET' not in str(caught.value)
    assert 'fake-token-that-must-not-appear' not in str(caught.value)
    assert caught.value.hub_error_code == ''
    assert caught.value.hub_trace_id == ''


def test_invalid_body_trace_can_fall_back_to_valid_header(client, monkeypatch):
    reject(monkeypatch, json.dumps({'error_code': 'TIMEOUT', 'message': '请求超时',
                                   'trace_id': 'token=SECRET'}).encode(),
           {'X-Trace-Id': 'trace-header-123'})
    with pytest.raises(RuntimeError) as caught:
        client.invoke('llm.chat', 'chat')
    assert caught.value.hub_trace_id == 'trace-header-123'

