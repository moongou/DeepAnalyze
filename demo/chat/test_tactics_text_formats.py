import codecs
import pytest
from tactics.text_formats import extract_text
from tactics.eid_conversion import convert_eid


@pytest.mark.parametrize('encoding', ['utf-8','utf-8-sig','utf-16','gb18030'])
def test_chinese_text_encodings_and_line_anchors(encoding):
    result=extract_text('.txt','监管代码0010\n\n反证检查'.encode(encoding))
    assert result==[{'anchor':'line:1','text':'监管代码0010'},{'anchor':'line:3','text':'反证检查'}]


def test_html_ignores_active_hidden_and_external_content():
    result=extract_text('.html',b'<h1>Method</h1><script>secret()</script><p hidden>hidden</p><iframe src="http://internal/secret"></iframe><p>Verify</p><img src="http://remote">')
    text=' '.join(s['text'] for s in result)
    assert 'Method' in text and 'Verify' in text
    assert 'secret' not in text and 'hidden' not in text and 'http' not in text


def test_csv_preserves_codes_and_quoted_multiline_cells():
    result=extract_text('.csv','代码,解释\n0010,"前提\n反证"'.encode())
    assert result[1]['text']=='0010 | 前提\n反证'


def test_binary_text_and_missing_eid_component_are_explicit(monkeypatch):
    with pytest.raises(ValueError,match='二进制'):
        extract_text('.txt',b'\x00garbage')
    monkeypatch.delenv('DEEPANALYZE_EID_CONVERTER',raising=False)
    with pytest.raises(ValueError,match='永中专有'):
        convert_eid(b'proprietary bytes')


def test_text_source_roundtrips_through_portable_archive(tmp_path):
    from tactics.documents import add_source
    from tactics.store import TacticsStore
    from tactics.archive import export_archive, import_archive
    before,after=TacticsStore(tmp_path/'a'),TacticsStore(tmp_path/'b')
    source=add_source(before,'监管方法.txt','代码0010\n反证核查'.encode('gb18030'))
    before.create({'title':'文本学习','source_ids':[source['id']],'content':'核验代码与口径'})
    result=import_archive(after,export_archive(before))
    assert result['imported_sources']==1
    restored=after.sources()[0]
    assert restored['segments']==source['segments']
    assert after.source_path(restored['id']).read_bytes()=='代码0010\n反证核查'.encode('gb18030')


def test_html_preview_is_extracted_json_not_executable_html(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from tactics.documents import add_source
    from tactics.store import TacticsStore
    from tactics.routes import create_tactics_router
    source=add_source(TacticsStore(tmp_path/'alice'),'方法.html',b'<p>Verify</p><script>alert(1)</script>')
    app=FastAPI();app.include_router(create_tactics_router(lambda request:'alice',lambda user:tmp_path/user,None))
    with TestClient(app) as client:
        response=client.get('/api/tactics/sources/'+source['id']+'/preview')
        assert response.headers['content-type'].startswith('application/json')
        assert response.json()['preview_kind']=='extracted_text'
        assert 'Verify' in response.text and '<script>' not in response.text


def test_html_respects_declared_big5_encoding():
    text='<meta charset="big5"><p>風險分析</p>'
    assert extract_text('.html',text.encode('big5'))[0]['text']=='風險分析'


def test_eid_adapter_contract_and_invalid_output(tmp_path,monkeypatch):
    import sys
    adapter=tmp_path/'convert'
    adapter.write_text('#!'+sys.executable+'\nimport pathlib,sys\npathlib.Path(sys.argv[2]).write_bytes(pathlib.Path(sys.argv[1]).read_bytes())\n')
    adapter.chmod(0o700)
    monkeypatch.setenv('DEEPANALYZE_EID_CONVERTER',str(adapter))
    assert convert_eid(b'%PDF- test adapter output')==b'%PDF- test adapter output'
    with pytest.raises(ValueError,match='有效'):
        convert_eid(b'invalid')


def test_references_preserve_sheet_names_with_spaces():
    from tactics.learning import _check_references
    sources=[{'id':'s1','segments':[{'anchor':'sheet:Risk Review:row:2','text':'0010'}]}]
    content='依据 [source:s1 sheet:Risk Review:row:2]'
    assert _check_references(content,sources)==content
    with pytest.raises(ValueError):
        _check_references('依据 [source:s1 sheet:Risk Review:row:3]',sources)


def test_html_nested_hidden_elements_do_not_block_readable_body():
    data=b'<div style="display:none"><p style="display:none">hidden</p></div><p>Verify</p>'
    assert extract_text('.html',data)==[{'anchor':'block:1','text':'Verify'}]


def test_chunk_references_accept_real_offsets_and_reject_fabricated_offsets():
    from tactics.learning import _check_references
    sources=[{'id':'s1','segments':[{'anchor':'page:1','text':'x'*9000}]}]
    content='依据 [source:s1 page:1 chars:0-8000]'
    assert _check_references(content,sources)==content
    with pytest.raises(ValueError):
        _check_references('[source:s1 page:1 chars:0-9001]',sources)


def test_archive_rejects_filename_extension_mismatch():
    import hashlib
    from io import BytesIO
    from zipfile import ZipFile
    from tactics.archive import _source_data
    data=b'Method text'
    sha=hashlib.sha256(data).hexdigest()
    package=BytesIO()
    with ZipFile(package,'w') as archive:
        archive.writestr('sources/'+sha+'.eid',data)
    with ZipFile(BytesIO(package.getvalue())) as archive, pytest.raises(ValueError,match='后缀'):
        _source_data(archive,{'sha256':sha,'extension':'.eid','filename':'a.txt','size':len(data)})
