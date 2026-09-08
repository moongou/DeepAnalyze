from io import BytesIO
import zipfile
import pytest
from tactics.ofd_reader import extract_ofd


def package(extra=None, document=None, page=None):
    files = {'OFD.xml':'<OFD><DocBody><DocRoot>D/Document.xml</DocRoot></DocBody></OFD>',
             'D/Document.xml':document or '<Document><Pages><Page BaseLoc="P2.xml"/><Page BaseLoc="P1.xml"/></Pages></Document>',
             'D/P1.xml':page or '<Page><Content><Layer><TextObject Boundary="0 0 20 10"><TextCode>一</TextCode></TextObject></Layer></Content></Page>',
             'D/P2.xml':'<Page><Content><Layer><TextObject><TextCode>二</TextCode></TextObject></Layer></Content></Page>'}
    out = BytesIO()
    with zipfile.ZipFile(out,'w') as archive:
        for name,text in {**files,**(extra or {})}.items():
            archive.writestr(name,text)
    return out.getvalue()


def test_pages_follow_manifest_not_filename():
    result = extract_ofd(package())
    assert [s['text'] for s in result[:2]] == ['二','一']
    assert result[0]['anchor']=='document:1/page:1'


def test_template_and_spatial_order_and_disclosure():
    doc = '<Document><CommonData><TemplatePage ID="9" BaseLoc="T.xml"/></CommonData><Pages><Page BaseLoc="P1.xml"/></Pages><Attachments>Attachments.xml</Attachments></Document>'
    page = '<Page><Template TemplateID="9"/><Content><Layer><TextObject Boundary="0 30 20 5"><TextCode>下</TextCode></TextObject><TextObject Boundary="0 10 20 5"><TextCode>上</TextCode></TextObject><ImageObject/></Layer></Content></Page>'
    result = extract_ofd(package(document=doc,page=page,extra={'D/T.xml':'<Page><Content><Layer><TextObject><TextCode>模板</TextCode></TextObject></Layer></Content></Page>'}))
    assert '模板' in result[0]['text']
    assert result[0]['text'].index('上') < result[0]['text'].index('下')
    assert '附件' in result[-1]['text'] and '图片' in result[-1]['text']


@pytest.mark.parametrize('page',[
    '<Page><Content><Layer><ImageObject/></Layer></Content></Page>',
    '<Page><Content><Layer><TextObject><TextCode>\ue001</TextCode></TextObject></Layer></Content></Page>',
    '<Page><Content><Layer><CompositeObject/></Layer></Content></Page>',
])
def test_unreadable_pages_fail_without_partial_success(page):
    with pytest.raises(ValueError):
        extract_ofd(package(page=page))


@pytest.mark.parametrize('name',['../evil.xml','/evil.xml','D/../evil.xml','D\\evil.xml'])
def test_reject_unsafe_zip_paths(name):
    with pytest.raises(ValueError):
        extract_ofd(package(extra={name:'x'}))


def test_reject_entity_and_missing_page():
    with pytest.raises(ValueError):
        extract_ofd(package(extra={'OFD.xml':'<!DOCTYPE OFD [<!ENTITY x "evil">]><OFD>&x;</OFD>'}))
    with pytest.raises(ValueError):
        extract_ofd(package(document='<Document><Pages><Page BaseLoc="missing.xml"/></Pages></Document>'))


def test_multiple_docbodies_preserved():
    data = package(extra={'OFD.xml':'<OFD><DocBody><DocRoot>D/Document.xml</DocRoot></DocBody><DocBody><DocRoot>D/Document.xml</DocRoot></DocBody></OFD>'})
    assert extract_ofd(data)[2]['anchor']=='document:2/page:1'


def test_duplicate_members_rejected():
    stream=BytesIO(package())
    with zipfile.ZipFile(stream,'a') as archive:
        archive.writestr('D/P1.xml','<Page/>')
    with pytest.raises(ValueError):
        extract_ofd(stream.getvalue())


def test_textcode_lines_do_not_glue_distinct_paragraphs():
    page='<Page><Content><Layer><TextObject Boundary="0 0 20 30"><TextCode X="0" Y="10">上</TextCode><TextCode X="10">同一行</TextCode><TextCode X="0" Y="20">下</TextCode></TextObject></Layer></Content></Page>'
    assert extract_ofd(package(page=page))[1]['text']=='上同一行\n下'


@pytest.mark.parametrize('attr',[ 'CTM="0 1 -1 0 0 0"', 'Boundary="NaN 0 1 1"', 'ReadDirection="90"'])
def test_reject_uninterpretable_coordinates(attr):
    page=f'<Page><Content><Layer><TextObject {attr}><TextCode>文字</TextCode></TextObject></Layer></Content></Page>'
    with pytest.raises(ValueError):
        extract_ofd(package(page=page))


def test_template_footer_stays_after_body():
    doc='<Document><CommonData><TemplatePage ID="9" BaseLoc="T.xml"/></CommonData><Pages><Page BaseLoc="P1.xml"/></Pages></Document>'
    page='<Page><Template TemplateID="9"/><Content><Layer><TextObject Boundary="0 10 20 5"><TextCode>正文</TextCode></TextObject></Layer></Content></Page>'
    footer='<Page><Content><Layer><TextObject Boundary="0 200 20 5"><TextCode>页脚</TextCode></TextObject></Layer></Content></Page>'
    assert extract_ofd(package(document=doc,page=page,extra={'D/T.xml':footer}))[0]['text']=='正文\n页脚'
