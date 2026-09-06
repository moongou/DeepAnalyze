from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from dataset_api import create_dataset_router


def client_for(tmp_path):
    def workspace(owner, session):
        if '/' in session or session in {'.','..'}: raise ValueError('invalid session')
        return tmp_path/owner/session
    app=FastAPI()
    app.include_router(create_dataset_router(
        lambda request: request.headers.get('x-test-user'), workspace,
        preview=lambda p,max_rows: {'columns':['code'],'rows':[{'code':'001'}],'row_count':100},
        export_csv=lambda p,d: d.write_text('code\n001\n'),
    ))
    return TestClient(app)


def test_preview_requires_auth_and_resolves_within_owner(tmp_path):
    p=tmp_path/'alice'/'s'/'generated';p.mkdir(parents=True);(p/'data.parquet').touch()
    client=client_for(tmp_path)
    url='/api/datasets/preview?session_id=s&path=generated/data.parquet'
    assert client.get(url).status_code==401
    assert client.get(url,headers={'x-test-user':'bob'}).status_code==404
    response=client.get(url,headers={'x-test-user':'alice'})
    assert response.status_code==200
    assert response.json()['rows'][0]['code']=='001'
    assert response.json()['preview_count']==1


def test_rejects_traversal_and_symlink(tmp_path):
    base=tmp_path/'alice'/'s';base.mkdir(parents=True)
    other=tmp_path/'other.parquet';other.touch();(base/'link.parquet').symlink_to(other)
    client=client_for(tmp_path)
    for path in ['../../other.parquet','/tmp/other.parquet','link.parquet']:
        response=client.get('/api/datasets/preview',params={'session_id':'s','path':path},headers={'x-test-user':'alice'})
        assert response.status_code==400


def test_export_returns_attachment_without_overwriting_existing_files(tmp_path):
    base=tmp_path/'alice'/'s';base.mkdir(parents=True);(base/'data.parquet').touch();(base/'data.csv').write_text('keep')
    response=client_for(tmp_path).get('/api/datasets/export-csv',params={'session_id':'s','path':'data.parquet'},headers={'x-test-user':'alice'})
    assert response.status_code==200
    assert response.text=='code\n001\n'
    assert 'attachment' in response.headers['content-disposition']
    assert (base/'data.csv').read_text()=='keep'


def test_real_parquet_preview_and_export_preserve_decimal_and_codes(tmp_path):
    from decimal import Decimal
    from dataset_artifacts import write_dataset
    base = tmp_path / 'alice' / 's'
    base.mkdir(parents=True)
    write_dataset([('001', Decimal('123456789012345678.1234'), None)],
                  ['code', 'amount', 'missing'], base / 'data.parquet', {})
    app = FastAPI()
    app.include_router(create_dataset_router(
        lambda request: request.headers.get('x-test-user'),
        lambda owner, session: tmp_path / owner / session))
    client = TestClient(app)
    params = {'session_id': 's', 'path': 'data.parquet'}
    headers = {'x-test-user': 'alice'}
    response = client.get('/api/datasets/preview', params=params, headers=headers)
    assert response.status_code == 200
    assert response.json()['rows'] == [{'code': '001', 'amount': '123456789012345678.1234', 'missing': None}]
    exported = client.get('/api/datasets/export-csv', params=params, headers=headers)
    assert exported.status_code == 200
    assert '001,123456789012345678.1234,' in exported.text
