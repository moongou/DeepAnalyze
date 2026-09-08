from pathlib import Path
from pptx import Presentation
from PIL import Image
from pptx_renderer import render_deck


def test_images_are_contained_and_source_notes_preserved(tmp_path):
    image = tmp_path / 'chart.png'
    Image.new('RGB', (1600, 400), 'white').save(image)
    pages = ({'kind':'cover', 'title':'风险研判', 'body':'范围说明'},
             {'kind':'image', 'title':'证据图', 'image':str(image), 'caption':'单位：万元', 'notes':'源数据未经改写'})
    assert render_deck(pages, tmp_path/'deck.pptx', '风险研判')
    deck = Presentation(tmp_path/'deck.pptx')
    picture = next(s for s in deck.slides[1].shapes if s.shape_type == 13)
    assert abs(picture.width / picture.height - 4) < 0.01
    assert picture.crop_left == picture.crop_right == picture.crop_top == picture.crop_bottom == 0
    assert '源数据未经改写' in deck.slides[1].notes_slide.notes_text_frame.text
    assert deck.slide_width / deck.slide_height > 1.77


def test_failed_image_preserves_existing_report(tmp_path):
    target = tmp_path/'deck.pptx'
    target.write_bytes(b'original')
    assert not render_deck(({'kind':'image','title':'图','image':str(tmp_path/'missing.png')},), target, '报告')
    assert target.read_bytes() == b'original'


def test_dense_table_splits_without_loss_or_small_text(tmp_path):
    rows = tuple(tuple(f'{row}{col}'+'数据'*17 for col in range(5)) for row in range(6))
    assert render_deck(({'kind':'table','title':'证据明细', 'headers':tuple('甲乙丙丁戊'),'rows':rows},), tmp_path/'table.pptx', '报告')
    deck = Presentation(tmp_path/'table.pptx')
    assert len(deck.slides) > 1
    tables = tuple(shape.table for slide in deck.slides for shape in slide.shapes if shape.has_table)
    actual = tuple(tuple(cell.text for cell in row.cells) for table in tables for row in tuple(table.rows)[1:])
    assert actual == rows
    assert all(run.font.size.pt >= 18 for table in tables for row in table.rows for cell in row.cells for p in cell.text_frame.paragraphs for run in p.runs)


def test_cover_text_and_image_explanation_stay_in_slide(tmp_path):
    path = tmp_path/'chart.png'
    Image.new('RGB', (400, 1200)).save(path)
    pages = ({'kind':'cover','title':'业务分析标题'*20,'body':'审慎研判'},
             {'kind':'text','title':'关键发现','body':'已有证据\n仍待核查'},
             {'kind':'image','title':'图表','image':str(path),'body':'来源说明'*20})
    assert render_deck(pages,tmp_path/'deck.pptx','报告')
    deck = Presentation(tmp_path/'deck.pptx')
    assert all(shape.left >= 0 and shape.top >= 0 and shape.left+shape.width <= deck.slide_width+2 and shape.top+shape.height <= deck.slide_height for slide in deck.slides for shape in slide.shapes)


def test_invalid_page_data_fails_cleanly(tmp_path):
    invalid = ((), ({'kind':'unknown'},), ({'kind':'cover','title':'长'*200},),
               ({'kind':'table','headers':()},),
               ({'kind':'table','headers':('a',),'rows':(('a','b'),)},),
               ({'kind':'table','headers':('a',),'rows':(('a'*10000,),)},))
    for pages in invalid:
        assert not render_deck(pages,tmp_path/'invalid.pptx','报告')
    assert not (tmp_path/'invalid.pptx').exists()


def test_short_statements_and_compact_grid_get_readable_layouts(tmp_path):
    paragraphs = ('企业低价行为仍需核查。', '规格与币种可能影响比较。', '不能直接作违法认定。')
    pages = ({'kind':'text','title':'重点','body':'证据只能支持当前范围内的判断。'},
             {'kind':'text','title':'核查建议','body':'\n\n'.join(paragraphs)})
    assert render_deck(pages,tmp_path/'layouts.pptx','报告')
    deck = Presentation(tmp_path/'layouts.pptx')
    statement = next(s for s in deck.slides[0].shapes if s.has_text_frame and s.text == pages[0]['body'])
    assert statement.text_frame.paragraphs[0].runs[0].font.size.pt == 24
    text_shapes = tuple(s for s in deck.slides[1].shapes if s.has_text_frame)
    assert all(any(s.text == part for s in text_shapes) for part in paragraphs)
    first = next(s for s in text_shapes if s.text == paragraphs[0])
    second = next(s for s in text_shapes if s.text == paragraphs[1])
    assert first.top == second.top and second.left > first.left
