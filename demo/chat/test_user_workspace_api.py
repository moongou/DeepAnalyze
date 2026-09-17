"""User-selected local inputs stay immutable and isolated per authenticated session."""
import io
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import user_workspace_api as api


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.include_router(api.create_user_workspace_router(
        lambda request: request.headers.get('x-user'),
        lambda owner, session: tmp_path / owner / session,
    ))
    app.add_middleware(api.UserWorkspaceBodyLimitMiddleware)
    with TestClient(app) as value:
        yield value


def upload(client, paths=('资料/codes.csv',), contents=(b'code\n001\n',), owner='alice', session='session_123'):
    return client.post('/api/user-workspace/import', headers={'x-user': owner} if owner else {},
        data={'paths': json.dumps(paths), 'session_id': session},
        files=[('files', (Path(path).name, content, 'application/octet-stream')) for path, content in zip(paths, contents)])


def test_authentication_and_account_isolation(client, tmp_path):
    assert upload(client, owner=None).status_code == 401
    for owner in ('alice', 'bob'):
        response = upload(client, owner=owner)
        assert response.status_code == 200, response.text
        row = response.json()['files'][0]
        assert (tmp_path / owner / 'session_123' / row['path']).read_bytes() == b'code\n001\n'
        assert row['size'] == 9


@pytest.mark.parametrize('path', ['../x.txt', '/x.txt', 'a/../x.txt', 'C:/x.txt', 'a\\x.txt',
    '.env', '.git/config.json', 'run.py', 'a\x00.txt', 'a//x.txt', '_document_text/x.txt', 'credentials.json'])
def test_rejects_unsafe_paths_without_publishing(client, tmp_path, path):
    assert upload(client, paths=(path,)).status_code == 400
    assert not list(tmp_path.rglob('codes.csv'))


@pytest.mark.parametrize('session', ['../other', 'a/b', 'a\\b', '', '.hidden', 'bad\x00'])
def test_rejects_unsafe_sessions(client, session):
    assert upload(client, session=session).status_code == 400


def test_repeated_uploads_do_not_overwrite(client, tmp_path):
    first = upload(client).json()['files'][0]['path']
    second = upload(client, contents=(b'code\n002\n',)).json()['files'][0]['path']
    assert first != second
    assert (tmp_path / 'alice/session_123' / first).read_bytes() == b'code\n001\n'


def test_whole_batch_validation_and_limits(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api, 'MAX_FILE_BYTES', 8)
    assert upload(client).status_code == 413
    monkeypatch.setattr(api, 'MAX_FILE_BYTES', 20)
    monkeypatch.setattr(api, 'MAX_TOTAL_BYTES', 15)
    assert upload(client, paths=('one.csv', 'two.csv'), contents=(b'12345678', b'12345678')).status_code == 413
    assert not list(tmp_path.rglob('*.csv'))
    assert upload(client, paths=('same.txt', 'same.txt'), contents=(b'one', b'two')).status_code == 400
    assert upload(client, paths=tuple(f'{i}.txt' for i in range(21)), contents=(b'x',)*21).status_code == 400


def test_document_sidecar_and_unreadable_warning(client, tmp_path):
    from docx import Document
    doc = Document()
    doc.add_paragraph('企业代码001，不得丢失前导零。')
    buffer = io.BytesIO()
    doc.save(buffer)
    response = upload(client, paths=('原始/报告.docx', '坏文件.pdf'), contents=(buffer.getvalue(), b'broken pdf'))
    assert response.status_code == 200, response.text
    first, second = response.json()['files']
    assert '001' in (tmp_path / 'alice/session_123' / first['text_path']).read_text()
    assert first['extraction_status'] == 'text_extracted'
    assert second['extraction_status'] == 'unavailable'
    assert response.json()['warnings']
    assert (tmp_path / 'alice/session_123' / first['path']).read_bytes() == buffer.getvalue()


def test_symlink_workspace_and_input_directory_rejected(client, tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    workspace = tmp_path / 'alice/session_123'
    workspace.mkdir(parents=True)
    (workspace / 'inputs').symlink_to(outside, target_is_directory=True)
    assert upload(client).status_code == 400
    assert list(outside.iterdir()) == []


def test_body_limit_and_unknown_fields(client):
    assert client.post('/api/user-workspace/import', headers={'content-length': str(api.MAX_TOTAL_BYTES + 2*1024*1024)}).status_code == 413
    response = client.post('/api/user-workspace/import', headers={'x-user': 'alice'},
        data={'session_id': 's', 'paths': '["one.txt"]', 'username': 'bob'}, files={'files': ('one.txt', b'x')})
    assert response.status_code == 400


def test_rate_limit_is_per_authenticated_account(client):
    for _ in range(10):
        assert upload(client).status_code == 200
    assert upload(client).status_code == 429
    assert upload(client, owner='bob').status_code == 200


def test_empty_malformed_and_conflicting_paths(client):
    assert upload(client, contents=(b'',)).status_code == 400
    assert upload(client, paths=('parent.txt', 'parent.txt/child.txt'), contents=(b'x', b'y')).status_code == 400
    result = client.post('/api/user-workspace/import', headers={'x-user': 'alice'},
        data={'session_id': 's', 'paths': '{broken'}, files={'files': ('one.txt', b'x')})
    assert result.status_code == 400
    assert 'JSON' in result.json()['detail']


def test_workspace_ancestor_symlink_is_rejected(client, tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (tmp_path / 'alice').symlink_to(outside, target_is_directory=True)
    assert upload(client).status_code == 400
    assert not list(outside.iterdir())


def test_disk_failure_is_friendly_and_removes_own_staging(client, tmp_path, monkeypatch):
    def broken(*args):
        raise OSError('internal private path should not escape')
    monkeypatch.setattr(api.os, 'rename', broken)
    response = upload(client)
    assert response.status_code == 503
    assert 'private path' not in response.text
    assert not list(tmp_path.rglob('.import-*'))


def test_async_auth_resolver_is_supported(tmp_path):
    async def resolve(request):
        return 'alice'
    app = FastAPI()
    app.include_router(api.create_user_workspace_router(resolve, lambda owner, session: tmp_path / owner / session))
    with TestClient(app) as client:
        assert upload(client).status_code == 200


def test_cancel_waits_for_document_worker_before_cleaning(tmp_path, monkeypatch):
    import asyncio
    import threading
    started, finished = threading.Event(), threading.Event()
    def extract(target, stage, number):
        started.set()
        finished.wait(timeout=2)
        return {}, ()
    monkeypatch.setattr(api, '_extract_document', extract)
    async def run():
        worker = asyncio.create_task(api._extract_safely(tmp_path / 'x', tmp_path, 1))
        await asyncio.to_thread(started.wait, 1)
        worker.cancel()
        await asyncio.sleep(.01)
        assert not worker.done()
        finished.set()
        with pytest.raises(asyncio.CancelledError):
            await worker
    asyncio.run(run())


def test_chunked_body_limit_keeps_413_status(client, monkeypatch):
    monkeypatch.setattr(api, 'MAX_TOTAL_BYTES', 16)
    monkeypatch.setattr(api, 'FORM_OVERHEAD_BYTES', 32)
    def chunks():
        yield b'--test\r\nContent-Disposition: form-data; name="paths"\r\n\r\n'
        yield b'x' * 100
    response = client.post('/api/user-workspace/import', headers={
        'x-user': 'alice', 'content-type': 'multipart/form-data; boundary=test'}, content=chunks())
    assert response.status_code == 413
