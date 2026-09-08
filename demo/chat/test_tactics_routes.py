"""HTTP-level ownership, bounded jobs, and source archive workflows."""
import io
import json
import time
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from tactics.routes import create_tactics_router, TacticsBodyLimitMiddleware
from tactics.store import TacticsStore
from tactics.learning import FINAL_FIELDS


def document_bytes():
    from docx import Document
    document = Document()
    document.add_paragraph('比较进口单价前要确认规格、单位和币种，排除合理商业解释。')
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


@pytest.fixture
def app(tmp_path):
    app = FastAPI()
    def model(owner,system,prompt):
        if '本轮为最终合成' in system:
            return json.dumps({key:'检查数据口径与反证并保留可验证的来源。' for key in FINAL_FIELDS},ensure_ascii=False)
        return json.dumps({'content':'检查数据口径、合理商业解释与反证。'},ensure_ascii=False)
    app.include_router(create_tactics_router(lambda req:req.headers.get('x-user'),lambda owner:tmp_path/owner,model))
    app.add_middleware(TacticsBodyLimitMiddleware)
    return app


def test_http_nodes_owner_review_history_usage(app):
    with TestClient(app) as client:
        assert client.get('/api/tactics/nodes').status_code==401
        headers = {'x-user':'alice'}
        node = client.post('/api/tactics/nodes',headers=headers,json={'title':'进口价格','content':'检查价格偏离前先确认规格和币种。'}).json()
        path = '/api/tactics/nodes/'+node['id']
        assert client.patch(path,headers={'x-user':'bob'},json={'title':'hacked'}).status_code==404
        assert client.post(path+'/publish',headers=headers).json()['status']=='published'
        assert client.post(path+'/unpublish',headers=headers).json()['status']=='draft'
        assert client.patch(path,headers=headers,json={'content':'新增反证检查，比较合理商业原因。'}).status_code==200
        assert len(client.get(path+'/history',headers=headers).json()['items'])==4
        assert client.get('/api/tactics/usage',headers=headers).json()=={'items':[]}
        assert client.delete(path,headers=headers).json()=={'success':True}
        assert client.patch(path,headers=headers,json={'title':None}).status_code==400


def test_http_upload_generate_sources_and_portable_import(app):
    headers = {'x-user':'alice'}
    with TestClient(app) as client:
        upload = client.post('/api/tactics/sources',headers=headers,files=[('files',('分析.docx',document_bytes(),'application/octet-stream'))])
        assert upload.status_code==200,upload.text
        source = upload.json()['items'][0]
        assert source['segment_count']==1 and '视觉' in source['coverage']
        path = '/api/tactics/sources/'+source['id']
        assert client.get(path+'/file',headers=headers).status_code==200
        assert client.get(path+'/file',headers={'x-user':'bob'}).status_code==404
        assert len(client.get('/api/tactics/sources',headers=headers).json()['items'])==1
        started = client.post('/api/tactics/generate',headers=headers,json={'title':'进口价格核查','source_ids':[source['id']]})
        assert started.status_code==202,started.text
        jobpath = '/api/tactics/jobs/'+started.json()['job_id']
        for _ in range(100):
            job = client.get(jobpath,headers=headers).json()
            if job['status'] in ('completed','failed'):
                break
            time.sleep(.01)
        assert job['status']=='completed',job
        assert client.post(jobpath+'/retry',headers=headers).status_code==400
        assert client.get(jobpath,headers={'x-user':'bob'}).status_code==404
        package = client.get('/api/tactics/export',headers=headers)
        restored = client.post('/api/tactics/import',headers={'x-user':'bob'},files={'file':('backup.zip',package.content,'application/zip')})
        assert restored.json()=={'imported_nodes':1,'imported_sources':1}


def test_persisted_job_without_worker_becomes_retryable(app,tmp_path):
    headers = {'x-user':'alice'}
    store = TacticsStore(tmp_path/'alice')
    job = store.create_job({'title':'待重试','source_ids':[]})
    with TestClient(app) as client:
        result = client.get('/api/tactics/jobs/'+job,headers=headers).json()
        assert result['status']=='interrupted'
        assert client.post('/api/tactics/jobs/'+job+'/retry',headers=headers).status_code==400


def test_body_limits_and_invalid_payloads(app):
    with TestClient(app) as client:
        headers = {'x-user':'alice'}
        assert client.post('/api/tactics/nodes',headers={**headers,'content-length':str(2*1024*1024)},content=b'{}').status_code==413
        assert client.post('/api/tactics/nodes',headers=headers,json={'title':'x','username':'bob'}).status_code==422
        assert client.post('/api/tactics/sources',headers=headers,files={'files':('bad.docx',b'broken')}).status_code==400
        assert client.post('/api/tactics/import',headers=headers,files={'file':('bad.zip',b'broken')}).status_code==400
        assert client.post('/api/tactics/generate',headers=headers,json={'title':'x','source_ids':['not-owned']}).status_code==404


def test_docx_preview_polling_failure_retry_and_pdf_passthrough(app,monkeypatch,tmp_path):
    import office_conversion
    from reportlab.pdfgen import canvas
    headers = {'x-user':'alice'}
    output = io.BytesIO()
    pdf = canvas.Canvas(output)
    pdf.drawString(30,600,'Verified PDF preview')
    pdf.save()
    rendered = tmp_path/'preview.pdf'
    rendered.write_bytes(output.getvalue())
    calls = []
    def convert(path):
        calls.append(path)
        time.sleep(.12)
        if len(calls)==1:
            raise office_conversion.OfficePreviewError(422,'测试转换失败')
        return rendered
    monkeypatch.setattr(office_conversion,'convert_office',convert)
    with TestClient(app) as client:
        source = client.post('/api/tactics/sources',headers=headers,files={'files':('word.docx',document_bytes())}).json()['items'][0]
        path = '/api/tactics/sources/'+source['id']+'/preview'
        assert client.get(path,headers=headers).status_code==202
        time.sleep(.03)
        assert client.get(path,headers=headers).status_code==422
        assert client.get(path,headers=headers).status_code==202
        time.sleep(.03)
        assert client.get(path,headers=headers).content==output.getvalue()
        pdfsource = client.post('/api/tactics/sources',headers=headers,files={'files':('report.pdf',output.getvalue())}).json()['items'][0]
        assert client.get('/api/tactics/sources/'+pdfsource['id']+'/preview',headers=headers).content==output.getvalue()


def test_failed_model_job_can_retry_without_reusing_old_failure(tmp_path):
    app = FastAPI()
    calls = []
    def model(owner,system,prompt):
        calls.append(prompt)
        if len(calls)==1:
            raise RuntimeError('private model failure details')
        if '本轮为最终合成' in system:
            return json.dumps({key:'核查数据口径与替代解释，记录来源证据。' for key in FINAL_FIELDS})
        return json.dumps({'content':'检查价格与合理商业解释。'})
    app.include_router(create_tactics_router(lambda req:'alice',lambda owner:tmp_path/owner,model))
    with TestClient(app) as client:
        source = client.post('/api/tactics/sources',files={'files':('a.docx',document_bytes())}).json()['items'][0]
        first = client.post('/api/tactics/generate',json={'title':'学习','source_ids':[source['id']]}).json()['job_id']
        for _ in range(100):
            job = client.get('/api/tactics/jobs/'+first).json()
            if job['status']=='failed':
                break
            time.sleep(.01)
        assert job['status']=='failed' and 'private' not in job['error']
        second = client.post('/api/tactics/jobs/'+first+'/retry').json()['job_id']
        for _ in range(100):
            job = client.get('/api/tactics/jobs/'+second).json()
            if job['status']=='completed':
                break
            time.sleep(.01)
        assert second!=first and job['status']=='completed'


def test_chunked_body_is_bounded_before_handler(app):
    with TestClient(app) as client:
        chunks = (b'x'*600000 for _ in range(2))
        result = client.post('/api/tactics/nodes',headers={'x-user':'alice','content-type':'application/json'},content=chunks)
        assert result.status_code in (400,413)
