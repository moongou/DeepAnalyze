from pathlib import Path
import pytest
from pptx_planner import plan_deck


def test_long_content_preserved_without_truncation(tmp_path):
    text = '依据证据审慎核查，不能认定违法。' * 250
    pages = plan_deck('# 标题\n\n## 发现\n'+text, str(tmp_path/'report.pptx'), '标题')
    body = ''.join(p.get('body', '') for p in pages if p['kind'] != 'cover')
    assert body == text
    assert len(pages) > 3
    assert all(len(p.get('body','')) <= 550 for p in pages)


def test_all_images_kept_and_empty_table_cells_do_not_shift(tmp_path):
    from PIL import Image
    for i in range(3):
        Image.new('RGB', (100, 50)).save(tmp_path/f'{i}.png')
    md = '# 分析\n\n' + '\n'.join(f'![证据{i}]({i}.png)' for i in range(3))
    md += '\n\n|对象|金额|限制|\n|---|---|---|\n|001||待核查|'
    pages = plan_deck(md, str(tmp_path/'report.pptx'), '分析')
    assert len([p for p in pages if p['kind']=='image']) == 3
    table = next(p for p in pages if p['kind']=='table')
    assert table['rows'] == (('001','','待核查'),)


def test_missing_image_fails_instead_of_silent_omission(tmp_path):
    with pytest.raises(FileNotFoundError):
        plan_deck('![证据](missing.png)', str(tmp_path/'report.pptx'), '报告')


def test_wide_table_retains_every_value(tmp_path):
    headers = tuple(f'字段{i}' for i in range(8))
    values = tuple(f'数值{i}' for i in range(8))
    md = '|'+ '|'.join(headers)+'|\n|'+'|'.join(['---']*8)+'|\n|'+'|'.join(values)+'|'
    pages = plan_deck(md, str(tmp_path/'r.pptx'), '报告')
    assert all(value in ''.join(p.get('body','') for p in pages) for value in values)


def test_public_report_api_preserves_original_on_missing_asset(tmp_path):
    from agent_utils import generate_report_pptx
    output = tmp_path/'report.pptx'
    output.write_bytes(b'previous report')
    assert generate_report_pptx('![missing](missing.png)', str(output)) is False
    assert output.read_bytes() == b'previous report'


def test_public_report_api_embeds_all_images_and_editable_table(tmp_path):
    from agent_utils import generate_report_pptx
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from PIL import Image
    for i in range(3):
        Image.new('RGB',(200+i*50,100),(i*60,100,100)).save(tmp_path/f'{i}.png')
    md = '# 专项分析\n\n## 证据\n说明与限制。\n'+ '\n'.join(f'![图{i}]({i}.png)' for i in range(3))
    md += '\n\n## 对象\n|对象|金额|限制|\n|---|---|---|\n|001|12.50|待核查|'
    path=tmp_path/'report.pptx'
    assert generate_report_pptx(md, str(path), title='专项分析')
    deck=Presentation(path)
    assert sum(s.shape_type == MSO_SHAPE_TYPE.PICTURE for slide in deck.slides for s in slide.shapes)==3
    tables=[s.table for slide in deck.slides for s in slide.shapes if s.has_table]
    assert tables[0].cell(1,0).text=='001'
    assert tables[0].cell(1,1).text=='12.50'


def test_source_links_and_limitations_survive_planning(tmp_path):
    md='## 依据与限制\n[证据 E01](evidence/E01.csv)\n尚未核查不能作为正常样本。'
    pages=plan_deck(md,str(tmp_path/'r.pptx'),'报告')
    text=''.join(p.get('body','') for p in pages)
    assert 'evidence/E01.csv' in text
    assert '尚未核查不能作为正常样本。' in text


def test_long_lines_and_many_paragraphs_are_split(tmp_path):
    text='\n\n'.join('中文' * 55 for _ in range(12))
    pages=plan_deck('## 密集内容\n'+text,str(tmp_path/'r.pptx'),'报告')
    content=tuple(p for p in pages if p['kind']=='text')
    assert len(content)>3
    assert ''.join(p['body'] for p in content)==text


def test_remote_images_never_trigger_network(tmp_path):
    with pytest.raises(ValueError,match='本地'):
        plan_deck('![image](https://example.com/chart.png)',str(tmp_path/'r.pptx'),'报告')


def test_automatic_export_uses_shared_compiler(tmp_path):
    import ast
    from pptx import Presentation
    source=ast.parse(Path(__file__).with_name('backend.py').read_text())
    function=next(node for node in source.body if isinstance(node,ast.FunctionDef) and node.name=='_save_pptx')
    from datetime import datetime
    from report_filenames import safe_report_filename_stem
    import traceback, re, os
    namespace={'Path':Path,'uniquify_path':lambda path:path,'datetime':datetime,'traceback':traceback,'re':re,'os':os,
               '_safe_report_filename_stem':safe_report_filename_stem}
    exec(compile(ast.Module(body=[function],type_ignores=[]),'<backend>','exec'),namespace)
    output=namespace['_save_pptx']('# 实际报告标题\n\n## 限制\n保持证据不足结论。','自动报告',str(tmp_path))
    assert output and Presentation(output).slides[1].notes_slide.notes_text_frame.text.endswith('保持证据不足结论。')


def test_figure_caption_stays_with_image_not_an_empty_text_slide(tmp_path):
    from PIL import Image
    Image.new('RGB',(100,50)).save(tmp_path/'chart.png')
    pages=plan_deck('## 趋势\n图 3：已核验的月度分布\n![internal_name](chart.png)',str(tmp_path/'r.pptx'),'报告')
    assert len(pages)==2
    assert pages[1]['caption']=='图 3：已核验的月度分布'
