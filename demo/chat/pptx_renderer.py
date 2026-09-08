"""Offline, editable presentation rendering with deterministic readable layouts."""
import logging
import math
import os
from pathlib import Path
import tempfile
import unicodedata

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

LOG = logging.getLogger(__name__)
WIDTH, HEIGHT = 13.333333, 7.5
INK, TEAL, AMBER = '202D32', '12665E', 'B57918'
MUTED, PALE, RULE = '596A70', 'F0F6F5', 'D8E4E1'
FONT = 'Noto Sans CJK SC'
CONTENT_WIDTH = 11.85


def _color(value):
    return RGBColor.from_string(value)


def _rect(slide, x, y, w, h, color):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = _color(color)
    shape.line.fill.background()
    return shape


def _font(run, size, color, bold=False):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = _color(color)
    # PowerPoint and LibreOffice need the East Asian face, not only Latin font.
    east_asian = OxmlElement('a:ea')
    east_asian.set('typeface', FONT)
    run._r.get_or_add_rPr().append(east_asian)


def _text(slide, text, x, y, w, h, size=18, color=INK, bold=False):
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0)
    frame.margin_top = frame.margin_bottom = Inches(0)
    for index, line in enumerate(str(text).split('\n')):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.space_after = Pt(9)
        paragraph.line_spacing = 1.2
        run = paragraph.add_run()
        run.text = line
        _font(run, size, color, bold)
    return shape


def _units(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in str(text))


def _header(slide, title, kind):
    _rect(slide, .0, .0, WIDTH, .075, TEAL)
    label = {'text':'分析与研判', 'image':'图表证据', 'table':'数据明细'}.get(kind, '专项分析')
    _text(slide, label, .74, .32, 11.8, .28, 11, TEAL, True)
    _text(slide, title, .74, .79, CONTENT_WIDTH, 1.13, 28, INK, True)


def _footer(slide, title, number, total):
    _rect(slide, .74, 6.97, CONTENT_WIDTH, .012, RULE)
    short = title if len(title) <= 42 else title[:41]+'…'
    _text(slide, short, .74, 7.08, 10.4, .23, 10, MUTED)
    _text(slide, f'{number:02d} / {total:02d}', 11.57, 7.07, 1.05, .25, 10, TEAL)


def _cover(slide, page):
    slide.background.fill.fore_color.rgb = _color(TEAL)
    _rect(slide, .0, .0, .16, HEIGHT, AMBER)
    _text(slide, 'DEEPANALYZE  /  专项分析', .76, .67, 11.5, .35, 13, 'FFFFFF', True)
    title = str(page.get('title', '分析报告'))
    size = 34 if _units(title) <= 130 else 28
    if _units(title) > 360:
        raise ValueError('PPTX 封面标题过长，请使用简短报告名，完整名称保留在正文。')
    _text(slide, title, .76, 1.72, 11.6, 3.80, size, 'FFFFFF', True)
    _rect(slide, .76, 5.77, 11.6, .012, RULE)
    _text(slide, page.get('body', ''), .76, 6.02, 11.6, .65, 18, 'FFFFFF')


def _body(slide, page):
    body = str(page.get('body', ''))
    paragraphs = tuple(part for part in body.split('\n\n') if part.strip())
    compact_grid = 2 <= len(paragraphs) <= 4 and all(
        len(part) <= 100 and '\n' not in part for part in paragraphs)
    if compact_grid:
        for index, part in enumerate(paragraphs):
            x, y = .76 + (index % 2) * 6.04, 2.25 + (index // 2) * 2.24
            _text(slide, f'{index+1:02d}', x, y, .48, .35, 14, TEAL, True)
            _text(slide, part, x+.56, y, 5.10, 2.02, 18)
        return
    visual_lines = sum(max(1, math.ceil(_units(line)/68)) for line in body.split('\n'))
    estimated_points = visual_lines * 24 * 1.2 + len(body.split('\n')) * 9
    size = 24 if len(paragraphs) == 1 and len(body) <= 180 and estimated_points <= 4.4 * 72 else 18
    _text(slide, body, .76, 2.22, 11.65, 4.50, size)


def _image(slide, page):
    path = Path(page.get('image', ''))
    if not path.is_file():
        raise FileNotFoundError(f'PPTX 图表不存在：{path}')
    with Image.open(path) as source:
        width, height = source.size
        source.verify()
    if width <= 0 or height <= 0:
        raise ValueError('PPTX 图表尺寸无效')
    body = str(page.get('body', ''))
    if len(body) > 120:
        raise ValueError('PPTX 图表页说明过长，请拆分为正文页')
    top, available_height = (3.10, 3.07) if body else (2.12, 4.05)
    if body:
        _text(slide, body, .76, 2.12, 11.65, .88, 18)
    scale = min(CONTENT_WIDTH / width, available_height / height)
    w, h = width * scale, height * scale
    slide.shapes.add_picture(str(path), Inches(.74+(CONTENT_WIDTH-w)/2), Inches(top+(available_height-h)/2), width=Inches(w), height=Inches(h))
    caption = str(page.get('caption', ''))
    _text(slide, caption, .76, 6.29, 11.65, .56, 14, MUTED)


def _row_height(values, columns):
    # Conservative CJK metrics plus cell padding; never shrink dense data.
    chars_per_line = max(1, int(((CONTENT_WIDTH / columns) - .24) * 72 / 18))
    lines = max((sum(max(1, math.ceil(_units(part)/2/chars_per_line)) for part in str(value).split('\n')) for value in values), default=1)
    return max(.53, lines * .31 + .18)


def _table_pages(page):
    headers = tuple(page.get('headers', ()))
    if not headers or len(headers) > 5:
        raise ValueError('PPTX 数据表必须包含 1 至 5 列表头')
    header_height = _row_height(headers, len(headers))
    rows, height, sequence = (), header_height, page.get('continuation', 0)
    for row in page.get('rows', ()):
        if len(row) != len(headers):
            raise ValueError('PPTX 数据表行列数不一致')
        row_height = _row_height(row, len(headers))
        if header_height + row_height > 4.55:
            raise ValueError('PPTX 单元格内容过长，请将记录拆为正文页')
        if rows and height + row_height > 4.55:
            yield {**page, 'rows':rows, 'continuation':sequence}
            rows, height, sequence = (), header_height, sequence+1
        rows, height = (*rows, tuple(row)), height+row_height
    yield {**page, 'rows':rows, 'continuation':sequence}


def _table(slide, page):
    headers, rows = tuple(page['headers']), tuple(page.get('rows', ()))
    values = (headers, *rows)
    heights = tuple(_row_height(row, len(headers)) for row in values)
    shape = slide.shapes.add_table(len(values), len(headers), Inches(.74), Inches(2.15), Inches(CONTENT_WIDTH), Inches(sum(heights)))
    table = shape.table
    for index, values_row in enumerate(values):
        table.rows[index].height = Inches(heights[index])
        for column, value in enumerate(values_row):
            cell = table.cell(index, column)
            cell.margin_left = cell.margin_right = Inches(.10)
            cell.margin_top = cell.margin_bottom = Inches(.06)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _color(TEAL if index == 0 else PALE if index % 2 else 'FFFFFF')
            cell.text_frame.word_wrap = True
            cell.text = str(value)
            for paragraph in cell.text_frame.paragraphs:
                paragraph.space_after = Pt(0)
                paragraph.line_spacing = 1.1
                for run in paragraph.runs:
                    _font(run, 18, 'FFFFFF' if index == 0 else INK, index == 0)


def _slide(deck, page, title, number, total):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = _color('FFFFFF')
    kind = page.get('kind')
    if kind == 'cover':
        _cover(slide, page)
    else:
        heading = str(page.get('title', title))
        if page.get('continuation'):
            heading += '（续）'
        _header(slide, heading, kind)
        renderer = {'text':_body, 'image':_image, 'table':_table}.get(kind)
        if renderer is None:
            raise ValueError(f'PPTX 页面类型不支持：{kind}')
        renderer(slide, page)
        _footer(slide, title, number, total)
    note = page.get('notes') or '\n\n'.join(str(page.get(key, '')) for key in ('title', 'body', 'caption'))
    slide.notes_slide.notes_text_frame.text = str(note)


def render_deck(pages, output_path, title='分析报告'):
    """Write an offline PPTX atomically. Invalid assets preserve the prior file."""
    temporary = None
    try:
        expanded = tuple(part for page in pages for part in (_table_pages(page) if page.get('kind') == 'table' else (page,)))
        if not expanded:
            raise ValueError('PPTX 没有可生成的页面')
        deck = Presentation()
        deck.slide_width, deck.slide_height = Inches(WIDTH), Inches(HEIGHT)
        deck.core_properties.title = str(title)
        for index, page in enumerate(expanded, 1):
            _slide(deck, page, str(title), index, len(expanded))
        target = Path(output_path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.pptx-', suffix='.pptx', delete=False) as handle:
            temporary = Path(handle.name)
        deck.save(str(temporary))
        Presentation(str(temporary))
        os.replace(temporary, target)
        return True
    except Exception:
        LOG.exception('PPTX 生成失败；请检查图表、页面数据及输出目录，原文件已保留')
        return False
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
