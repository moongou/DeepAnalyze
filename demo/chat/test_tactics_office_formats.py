from io import BytesIO
from zipfile import ZipFile
import pytest
from tactics.office_formats import extract_office


def packed(entries):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return stream.getvalue()


def test_xlsx_all_sheets_and_formula_are_preserved():
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '业务'
    sheet.append(['代码', '值', '计算'])
    sheet.append(['0012', 12, '=B2*2'])
    sheet.print_area = 'A1:A1'
    workbook.create_sheet('反证').append(['排除原因'])
    stream = BytesIO(); workbook.save(stream)
    segments = extract_office('.xlsx', stream.getvalue())
    text = '\n'.join(s['text'] for s in segments)
    assert '0012' in text and '=B2*2' in text and '未重算' in text
    assert '排除原因' in text
    assert any('业务' in s['anchor'] for s in segments)


def test_pptx_notes_tables_and_body():
    from pptx import Presentation
    from pptx.util import Inches
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = '风险目标'
    slide.shapes.add_table(1, 1, 0, Inches(2), Inches(4), Inches(1)).table.cell(0, 0).text = '0012'
    slide.notes_slide.notes_text_frame.text = '反证路径'
    stream = BytesIO(); deck.save(stream)
    result = extract_office('.pptx', stream.getvalue())
    assert all(term in result[0]['text'] for term in ['风险目标','0012','反证路径'])


@pytest.mark.parametrize('extension', ['.doc', '.ppt', '.xls', '.rtf', '.xlsx', '.pptx', '.odt'])
def test_mislabeled_file_rejected(extension):
    with pytest.raises(ValueError):
        extract_office(extension, b'not a document')


def test_macro_and_external_resource_rejected():
    for entries in [
        {'xl/workbook.xml':'<x/>', 'xl/vbaProject.bin':'x'},
        {'xl/workbook.xml':'<x/>', 'a.rels':'<Relationships><Relationship TargetMode="External" Type="image"/></Relationships>'},
    ]:
        with pytest.raises(ValueError):
            extract_office('.xlsx', packed(entries))


def test_rtf_converts_only_local_snapshot(monkeypatch, tmp_path):
    import office_conversion
    import tactics.documents
    output = tmp_path/'preview.pdf'; output.write_bytes(b'%PDF-test')
    def convert(source):
        assert source.suffix == '.rtf'
        assert source.read_bytes().startswith(b'{\\rtf')
        return output
    monkeypatch.setattr(office_conversion, 'convert_office', convert)
    monkeypatch.setattr(tactics.documents, '_pdf_segments', lambda data: [{'anchor':'page:1','text':'本地转换'}])
    assert extract_office('.rtf', b'{\\rtf1 sample}')[0]['text'] == '本地转换'
    with pytest.raises(ValueError):
        extract_office('.rtf', b'{\\rtf1 \\object malicious}')


def test_odf_text_and_type_validation():
    xml = '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text><text:p>核查逻辑</text:p></office:text></office:body></office:document-content>'
    data = packed({'mimetype':'application/vnd.oasis.opendocument.text','content.xml':xml})
    assert extract_office('.odt', data)[0]['text'] == '核查逻辑'
    with pytest.raises(ValueError):
        extract_office('.ods', data)


def test_ods_all_sheets_repeated_cells_and_formulas():
    xml = '''<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet><table:table table:name="主要"><table:table-row><table:table-cell table:number-columns-repeated="2"><text:p>0012</text:p></table:table-cell><table:table-cell table:formula="of:=1+1"><text:p>2</text:p></table:table-cell></table:table-row></table:table><table:table table:name="反证"><table:table-row><table:table-cell><text:p>合理原因</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
    data = packed({'mimetype':'application/vnd.oasis.opendocument.spreadsheet', 'content.xml':xml})
    result = extract_office('.ods', data)
    assert '0012 | 0012' in result[0]['text'] and '未重算' in result[0]['text']
    assert result[1] == {'anchor':'sheet:反证:row:1','text':'合理原因'}


def test_xlsx_numeric_code_format_and_bounds():
    from openpyxl import Workbook
    book = Workbook(); sheet = book.active
    sheet['A1'] = 12; sheet['A1'].number_format = '0000'
    stream = BytesIO(); book.save(stream)
    assert extract_office('.xlsx', stream.getvalue())[0]['text'] == '0012'
    sheet['A100001'] = 'x'
    stream = BytesIO(); book.save(stream)
    with pytest.raises(ValueError, match='单元格'):
        extract_office('.xlsx', stream.getvalue())


def test_missing_converter_is_clear(monkeypatch):
    import office_conversion
    def fail(source):
        raise office_conversion.OfficePreviewError(503, '缺少LibreOffice')
    monkeypatch.setattr(office_conversion, 'convert_office', fail)
    with pytest.raises(ValueError, match='LibreOffice'):
        extract_office('.rtf', b'{\\rtf1 sample}')


def test_empty_slide_does_not_pretend_image_understood():
    from pptx import Presentation
    deck = Presentation(); deck.slides.add_slide(deck.slide_layouts[6])
    stream = BytesIO(); deck.save(stream)
    with pytest.raises(ValueError, match='无可读文字'):
        extract_office('.pptx', stream.getvalue())


@pytest.mark.parametrize('entry', ['../x', 'xl/vbaProject.bin', 'xl/embeddings/oleObject1.bin'])
def test_unsafe_archive_members_rejected(entry):
    with pytest.raises(ValueError):
        extract_office('.xlsx', packed({'xl/workbook.xml':'<x/>', entry:'x'}))


def test_unknown_extension_rejected():
    with pytest.raises(ValueError, match='不支持'):
        extract_office('.exe', b'x')


def test_real_legacy_xls_fixture_keeps_codes():
    from pathlib import Path
    source = Path(__file__).parent/'fixtures/business_knowledge/legacy_codes.xls'
    result = extract_office('.xls', source.read_bytes())
    assert any('001' in row['text'] for row in result)
    assert any('000' in row['text'] for row in result)
    assert result[0]['anchor'] == 'workbook:notice'
