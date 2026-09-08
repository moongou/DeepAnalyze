"""Offline schema fusion and portable methodology smoke; synthetic data only."""
from io import BytesIO
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'demo' / 'chat'))

from docx import Document
from confirmed_dictionary import DictionaryStore
from tactics.archive import export_archive, import_archive
from tactics.documents import add_source
from tactics.store import TacticsStore, build_tactics_context


def main():
    with tempfile.TemporaryDirectory(prefix='deepanalyze-knowledge-smoke-') as directory:
        root = Path(directory)
        dictionary = DictionaryStore(root / 'dictionary')
        dictionary.rebuild({'source_id': 'synthetic', 'tables': [{
            'name': 'base_data.declarations', 'columns': [
                {'name': 'trade_code', 'type': 'VARCHAR(4)', 'length': 4},
            ],
        }]}, [{'table_name': 'declarations', 'field_name': 'trade_code',
               'description': '监管方式代码', 'code_values': '0010=一般贸易',
               'data_type': 'INTEGER', 'filename': '合成字典.xlsx'}])
        found = dictionary.fields('synthetic', 'base_data.declarations', q='0010')
        assert found['total'] == 1
        assert found['items'][0]['data_type'] == 'VARCHAR(4)'
        assert found['items'][0]['data_length'] == '4'

        original = TacticsStore(root / 'mac-account')
        document = Document()
        document.add_paragraph('持续低价分析：先核对单位、币种和可比商品，再验证低价是否持续。')
        document.add_paragraph('反证检查：规格差异和贸易条件可能解释价格变化。')
        stream = BytesIO()
        document.save(stream)
        source = add_source(original, '价格方法.docx', stream.getvalue())
        folder = original.create({'title': '价格风险', 'kind': 'folder'})
        tactic = original.create({
            'title': '持续低价分析', 'parent_id': folder['id'],
            'source_ids': [source['id']],
            'content': '## 适用条件\n可比商品价格分析。\n## 反证检查\n排除规格及单位差异。'
                       f"\n## 来源\n[source:{source['id']} paragraph:1]",
        })
        assert not build_tactics_context(original.root, '持续低价分析')
        original.publish(tactic['id'])
        assert '反证检查' in build_tactics_context(original.root, '持续低价分析')
        archive = export_archive(original)
        restored = TacticsStore(root / 'linux-account')
        summary = import_archive(restored, archive)
        assert summary['imported_nodes'] == 2 and summary['imported_sources'] == 1
        restored_source = restored.sources()[0]
        assert restored.source_path(restored_source['id']).read_bytes() == stream.getvalue()
        assert all(node['status'] == 'draft' for node in restored.list_nodes())
        restored_tactic = next(node for node in restored.list_nodes() if node['kind'] == 'tactic')
        assert restored_source['id'] in restored_tactic['content']
        restored.publish(restored_tactic['id'])
        assert '持续低价分析' in build_tactics_context(restored.root, '持续低价分析')
    print('Offline dictionary fusion, original documents and tactic export/import: OK')


if __name__ == '__main__':
    main()
