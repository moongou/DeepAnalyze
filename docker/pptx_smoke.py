"""Offline image-build check: local chart and editable table survive PPTX export."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'demo' / 'chat'))
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx_planner import plan_deck
from pptx_renderer import render_deck


def main():
    with tempfile.TemporaryDirectory(prefix='pptx-smoke-') as directory:
        root = Path(directory)
        Image.new('RGB', (200, 100), (25, 100, 90)).save(root/'chart.png')
        report = '# 离线报告\n\n## 证据\n图表与口径\n![图表](chart.png)\n\n|对象|金额|\n|---|---|\n|001|12.50|'
        output = root/'report.pptx'
        assert render_deck(plan_deck(report,str(output),'离线报告'),str(output),'离线报告')
        deck=Presentation(output)
        shapes=tuple(shape for slide in deck.slides for shape in slide.shapes)
        assert sum(shape.shape_type==MSO_SHAPE_TYPE.PICTURE for shape in shapes)==1
        table=next(shape.table for shape in shapes if shape.has_table)
        assert table.cell(1,0).text=='001' and table.cell(1,1).text=='12.50'
    print('Offline PPTX chart/table smoke passed')


if __name__ == '__main__':
    main()
