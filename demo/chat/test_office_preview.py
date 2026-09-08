from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from office_preview import create_office_router


def client(tmp_path, convert=None):
    app=FastAPI()
    def workspace(owner,session):
        if '/' in session or session in ('.','..'): raise ValueError()
        return tmp_path/owner/session
    def fake(source):
        out=tmp_path/'converted.pdf';out.write_bytes(b'%PDF-1.4 test');return out
    app.include_router(create_office_router(lambda r:r.headers.get('x-user'),workspace,convert or fake))
    return TestClient(app)


def test_office_is_authenticated_and_owner_scoped(tmp_path):
    root=tmp_path/'alice'/'s';root.mkdir(parents=True);(root/'报告.docx').touch()
    c=client(tmp_path);params={'session_id':'s','path':'报告.docx'}
    assert c.get('/api/office/preview',params=params).status_code==401
    assert c.get('/api/office/preview',params=params,headers={'x-user':'bob'}).status_code==404
    response=c.get('/api/office/preview',params=params,headers={'x-user':'alice'})
    assert response.status_code==200 and response.content.startswith(b'%PDF')
    assert response.headers['content-type']=='application/pdf'
    assert response.headers['cache-control']=='no-store'


def test_rejects_paths_symlinks_and_non_office(tmp_path):
    root=tmp_path/'alice'/'s';root.mkdir(parents=True)
    (tmp_path/'other.docx').touch();(root/'link.docx').symlink_to(tmp_path/'other.docx')
    for path in ('../../other.docx','/tmp/other.docx','link.docx','x.py'):
        assert client(tmp_path).get('/api/office/preview',params={'session_id':'s','path':path},headers={'x-user':'alice'}).status_code==400


def test_conversion_error_is_actionable_and_does_not_leak_path(tmp_path):
    root=tmp_path/'alice'/'s';root.mkdir(parents=True);(root/'r.pptx').touch()
    def fail(_):raise RuntimeError('/secret/internal/path')
    response=client(tmp_path,fail).get('/api/office/preview',params={'session_id':'s','path':'r.pptx'},headers={'x-user':'alice'})
    assert response.status_code==422 and '/secret' not in response.text


def test_cache_reuses_exact_bytes_and_invalidates_change(tmp_path,monkeypatch):
    import office_conversion as c
    monkeypatch.setattr(c,'_ROOT',tmp_path/'cache');c._ROOT.mkdir()
    calls=[]
    def run(source,directory):
        calls.append(source.read_bytes())
        pdf=directory/'document.pdf';pdf.write_bytes(b'%PDF-1.4 fake');return pdf
    monkeypatch.setattr(c,'_run',run)
    source=tmp_path/'source.docx';source.write_bytes(b'first')
    first=c.convert_office(source);assert c.convert_office(source)==first
    source.write_bytes(b'second');second=c.convert_office(source)
    assert first!=second and calls==[b'first',b'second']
    assert source.read_bytes()==b'second'


def test_macro_and_external_resources_rejected(tmp_path):
    from zipfile import ZipFile
    import office_conversion as c
    import pytest
    for filename,content in [('word/vbaProject.bin',b'macro'),('word/_rels/document.xml.rels',b'<Relationships><Relationship TargetMode="External" Type="image" Target="http://example.com/a.png"/></Relationships>')]:
        path=tmp_path/'input.docx'
        with ZipFile(path,'w') as z:z.writestr(filename,content)
        with pytest.raises(c.OfficePreviewError):c._validate_archive(path.read_bytes())


def test_office_rate_limit(tmp_path):
    c=client(tmp_path)
    for _ in range(120):c.get('/api/office/preview',params={'session_id':'s','path':'x.docx'},headers={'x-user':'alice'})
    assert c.get('/api/office/preview',params={'session_id':'s','path':'x.docx'},headers={'x-user':'alice'}).status_code==429


def test_missing_components_and_large_input_are_explicit(tmp_path,monkeypatch):
    import pytest
    import office_conversion as c
    monkeypatch.setattr(c.sys,'platform','linux')
    monkeypatch.setattr(c.shutil,'which',lambda _:None)
    with pytest.raises(c.OfficePreviewError,match='组件'):c._command(tmp_path/'x.docx',tmp_path,tmp_path)
    monkeypatch.setattr(c,'MAX_BYTES',5)
    source=tmp_path/'r.docx';source.write_bytes(b'123456')
    with pytest.raises(c.OfficePreviewError,match='上限'):c.convert_office(source)


def test_slow_conversion_returns_pollable_status_without_duplicate_work(tmp_path):
    import time
    root=tmp_path/'alice'/'s';root.mkdir(parents=True);(root/'r.docx').touch()
    calls=[]
    def slow(_):
        calls.append(1);time.sleep(.3)
        pdf=tmp_path/'r.pdf';pdf.write_bytes(b'%PDF-1.4 sample');return pdf
    with client(tmp_path,slow) as c:
        params={'session_id':'s','path':'r.docx'};headers={'x-user':'alice'}
        first=c.get('/api/office/preview',params=params,headers=headers)
        assert first.status_code==202
        time.sleep(.35)
        second=c.get('/api/office/preview',params=params,headers=headers)
        assert second.status_code==200 and len(calls)==1


def test_linux_converter_command_and_pdf_validation(tmp_path,monkeypatch):
    import office_conversion as c
    monkeypatch.setattr(c,'_ROOT',tmp_path)
    monkeypatch.setattr(c.sys,'platform','linux')
    monkeypatch.setattr(c.shutil,'which',lambda _: '/usr/bin/libreoffice')
    source=tmp_path/'source.docx';source.touch()
    observed=[]
    class Process:
        def __init__(self,command,**kwargs):
            observed.append((command,kwargs));(tmp_path/'source.pdf').write_bytes(b'%PDF-1.4 data')
        def wait(self,timeout=None):return 0
    monkeypatch.setattr(c.subprocess,'Popen',Process)
    assert c._run(source,tmp_path).suffix=='.pdf'
    assert observed[0][1]['env']['SAL_USE_VCLPLUGIN']=='svp'
    assert 'MacroSecurityLevel' in (tmp_path/'profile/user/registrymodifications.xcu').read_text()


def test_converter_timeout_stops_its_process_group(tmp_path,monkeypatch):
    import pytest
    import office_conversion as c
    monkeypatch.setattr(c,'_ROOT',tmp_path);monkeypatch.setattr(c.sys,'platform','linux')
    monkeypatch.setattr(c.shutil,'which',lambda _: '/usr/bin/libreoffice')
    killed=[]
    class Process:
        pid=99999
        def __init__(self,*args,**kwargs):pass
        def wait(self,timeout=None):
            if timeout is not None:raise c.subprocess.TimeoutExpired('converter',timeout)
            return 0
    monkeypatch.setattr(c.subprocess,'Popen',Process)
    monkeypatch.setattr(c.os,'killpg',lambda pid,sig:killed.append(pid))
    with pytest.raises(c.OfficePreviewError,match='超时'):c._run(tmp_path/'source.docx',tmp_path)
    assert killed==[99999]


def test_mac_command_uses_app_launcher_and_private_profile(tmp_path,monkeypatch):
    import office_conversion as c
    monkeypatch.setattr(c.sys,'platform','darwin')
    monkeypatch.setattr(c.Path,'exists',lambda _:True)
    command=c._command(tmp_path/'name with spaces.docx',tmp_path,tmp_path)
    assert command[0]=='/usr/bin/open'
    assert str(tmp_path/'name with spaces.docx')==command[-1]
    assert '-env:UserInstallation='+tmp_path.as_uri() in command
