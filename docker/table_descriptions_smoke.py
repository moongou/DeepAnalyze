"""Table description smoke for the packaged image: reading, validation, storage and analysis context; synthetic data only."""
from io import BytesIO
from pathlib import Path
import json
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'demo' / 'chat'))

from docx import Document
from openpyxl import Workbook
from table_catalog import TableDescription, attach_descriptions, description_brief
from table_descriptions import DescriptionStore, context, extract


def main():
    with tempfile.TemporaryDirectory(prefix='deepanalyze-descriptions-smoke-') as directory:
        root = Path(directory)
        document = Document()
        document.add_heading('报关数据表说明', level=0)
        document.add_heading('declarations', level=1)
        document.add_paragraph('declarations 报关单表：一行是一票报关单。')
        document.add_paragraph('金额只统计 status 为 cleared 的报关单；USD 按 7.2 折成人民币。')
        stream = BytesIO()
        document.save(stream)
        docx_bytes = stream.getvalue()
        segments = extract.read_document('报关数据表说明.docx', docx_bytes)
        assert any('cleared' in segment['text'] for segment in segments)
        assert segments[0]['anchor'].startswith('paragraph:')

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = '字段说明'
        sheet.append(['表名', '字段名', '中文名'])
        sheet.append(['enterprises', 'credit_code', '统一社会信用代码'])
        stream = BytesIO()
        workbook.save(stream)
        excel = extract.read_document('企业字段字典.xlsx', stream.getvalue())
        assert any('credit_code' in segment['text'] for segment in excel)
        assert excel[0]['anchor'].startswith('sheet:')

        for name, reason in (('scan.pdf', b'%PDF-1.4'), ('old.doc', b'old')):
            try:
                extract.read_document(name, reason)
                raise AssertionError(f'{name} should be rejected')
            except extract.DocumentError as error:
                assert str(error)

        def generate(system, prompt):
            # 模拟模型输出：一张合规的表、一张资料里没有的表、一条不逐字的引文。
            return json.dumps({'tables': [
                {'name': 'declarations', 'business_name': '报关单表', 'aliases': [], 'summary': '一行是一票报关单。',
                 'grain': '一行是一票报关单', 'caliber': '金额只统计 status 为 cleared 的报关单', 'caveats': '',
                 'fields': [{'name': 'status', 'meaning': '状态', 'codes': 'cleared 已结关'}],
                 'quotes': ['金额只统计 status 为 cleared 的报关单']},
                {'name': 'made_up_table', 'business_name': '', 'aliases': [], 'summary': '', 'grain': '', 'caliber': '',
                 'caveats': '', 'fields': [], 'quotes': ['金额只统计 status 为 cleared 的报关单']},
                {'name': 'declarations', 'business_name': '', 'aliases': [], 'summary': '编造', 'grain': '', 'caliber': '',
                 'caveats': '', 'fields': [], 'quotes': ['这句话不在资料里']},
            ], 'notes': []}, ensure_ascii=False)

        organized = extract.organize_document(segments, generate)
        names = [table['name'] for table in organized['tables']]
        assert names == ['declarations'], names
        assert organized['dropped']['bad_name'] == 1, organized['dropped']
        assert organized['tables'][0]['evidence'][0]['anchor'].startswith('paragraph:')

        store = DescriptionStore(root / 'account' / 'table_descriptions')
        imported = store.import_document('报关数据表说明.docx', docx_bytes)
        counts = store.apply_organized(imported, organized['tables'], organized['notes'], organized['dropped'], 'smoke')
        assert counts['created'] == 1, counts
        table_id = store.list_tables('报关单')['items'][0]['id']
        assert store.get_table(table_id)['status'] == 'draft'
        store.set_status(table_id, 'confirmed')
        again = store.apply_organized(imported, [{**organized['tables'][0], 'caliber': '被模型改过的口径'}], [], {}, 'smoke')
        assert again['skipped_confirmed'] == 1 and store.get_table(table_id)['caliber'] == '金额只统计 status 为 cleared 的报关单'

        exported = store.export()
        other = DescriptionStore(root / 'copy' / 'table_descriptions')
        assert other.restore_export(exported)['created'] == 1
        assert other.list_tables('cleared')['total'] == 1

        attached = attach_descriptions(['cus.declarations', 'cus.other'], [TableDescription(name='declarations', **{
            key: value for key, value in store.get_table(table_id)['content'].items() if key != 'name'})])
        assert set(attached) == {'cus.declarations'}, attached
        assert '报关单表' in description_brief(attached['cus.declarations'])
        section = context.build_context(
            [{'physical': 'cus.declarations', 'status': 'confirmed', 'content': store.get_table(table_id)['content']}],
            '统计报关单金额，列出前 5 名')
        assert section.startswith('# 表业务描述') and 'cleared' in section and 'cus.other' not in section
        assert context.build_context(
            [{'physical': 'cus.declarations', 'status': 'confirmed', 'content': store.get_table(table_id)['content']}],
            '今天天气怎么样') == ''
    print('table_descriptions_smoke: ok')


if __name__ == '__main__':
    main()
