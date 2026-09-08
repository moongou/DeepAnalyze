"""Offline document readers and cross-platform source archive: synthetic fixtures."""
from io import BytesIO
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'demo' / 'chat'))
from openpyxl import Workbook
from pptx import Presentation
from tactics.archive import export_archive, import_archive
from tactics.documents import add_source
from tactics.store import TacticsStore


def fixtures():
    book = Workbook()
    book.active.title = 'Risk Review'
    book.active['A1'] = 10
    book.active['A1'].number_format = '0000'
    book.create_sheet('反证')['A1'] = '核对币种单位'
    excel = BytesIO()
    book.save(excel)
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = '风险验证方法'
    slide.notes_slide.notes_text_frame.text = '先核对可比商品'
    slides = BytesIO()
    deck.save(slides)
    ofd = BytesIO()
    with ZipFile(ofd, 'w') as archive:
        archive.writestr('OFD.xml', '<OFD><DocBody><DocRoot>D/Document.xml</DocRoot></DocBody></OFD>')
        archive.writestr('D/Document.xml', '<Document><Pages><Page BaseLoc="P.xml"/></Pages></Document>')
        archive.writestr('D/P.xml', '<Page><Content><Layer><TextObject><TextCode>核查反证</TextCode></TextObject></Layer></Content></Page>')
    return (
        ('方法.txt', '监管代码0010\n反证核查'.encode('gb18030'), '0010'),
        ('方法.html', '<p>核查反证</p><script>UNSAFE()</script>'.encode(), '核查反证'),
        ('方法.xlsx', excel.getvalue(), '0010'),
        ('方法.pptx', slides.getvalue(), '先核对可比商品'),
        ('方法.ofd', ofd.getvalue(), '核查反证'),
    )


def main():
    with tempfile.TemporaryDirectory(prefix='tactics-formats-smoke-') as directory:
        before, after = (TacticsStore(Path(directory) / name) for name in ('before', 'after'))
        samples = fixtures()
        sources = tuple(add_source(before, name, data) for name, data, _ in samples)
        for source, (_, _, expected) in zip(sources, samples):
            text = '\n'.join(segment['text'] for segment in source['segments'])
            assert expected in text and 'UNSAFE' not in text
        before.create({'title': '跨格式战法', 'source_ids': [s['id'] for s in sources], 'content': '核对口径、数据与反证'})
        summary = import_archive(after, export_archive(before))
        assert summary['imported_sources'] == len(sources)
        for original in sources:
            restored = next(s for s in after.sources() if s['filename'] == original['filename'])
            assert restored['segments'] == original['segments']
            assert after.source_path(restored['id']).read_bytes() == before.source_path(original['id']).read_bytes()
    print('Offline TXT/HTML/XLSX/PPTX/OFD extraction and archive restore: OK')


if __name__ == '__main__':
    main()
