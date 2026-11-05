"""Real report completion must not add a second copy of authored business charts."""
import ast
from pathlib import Path
import re
from typing import Dict, List
from urllib.parse import quote

from PIL import Image
from pypdf import PdfReader
from pypdf.generic import ContentStream
import pytest

from pdf_utils import generate_pdf


@pytest.fixture
def inject():
    names = {
        '_strip_chart_appendix_section', '_build_image_keywords',
        '_build_image_caption', '_inject_images_into_report_text',
    }
    constants = {'REPORT_IMAGE_TOKEN_STOPWORDS', 'REPORT_IMAGE_KEYWORD_ALIASES'}
    nodes = [node for node in ast.parse(Path(__file__).with_name('backend.py').read_text()).body
             if isinstance(node, ast.FunctionDef) and node.name in names
             or isinstance(node, ast.Assign) and any(
                 isinstance(target, ast.Name) and target.id in constants for target in node.targets)
             or isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
             and node.target.id in constants]
    namespace = {'re': re, 'Path': Path, 'Dict': Dict, 'List': List}
    module = ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))
    exec(compile(module, 'real-report-image-completion', 'exec'), namespace)
    return namespace['_inject_images_into_report_text']


def chart(generated, name='业务图 (1).png', color=(50, 100, 200)):
    path = generated / name
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (80, 40), color).save(path)
    return path


def test_absolute_references_are_preserved_without_reinjection(inject, tmp_path):
    path = chart(tmp_path, 'concentration.png')
    markdown = f'# 业务报告\n\n集中度结论与原始口径。\n\n![原始中文图题]({path})\n\n后续业务结论。'

    completed = inject(markdown, [path.name])

    assert completed == markdown
    assert '如下图所示' not in completed


@pytest.mark.parametrize('reference', [
    'generated/chart.png',
    '<generated/业务图 (1).png>',
    '/workspace-files/rfg/session/generated/%E4%B8%9A%E5%8A%A1%E5%9B%BE%20%281%29.png?download=1#view',
    'http://127.0.0.1:4000/workspace-files/rfg/session/generated/chart.png?download=1',
])
def test_local_and_encoded_download_references_are_not_duplicated(inject, reference):
    name = '业务图 (1).png' if '业务图' in reference or '%E4%B8' in reference else 'chart.png'
    markdown = f'# 报告\n\n![保留作者图题]({reference})'

    assert inject(markdown, [name]) == markdown


def test_preserves_existing_appendix_images_and_business_text(inject):
    markdown = '# 报告\n\n原始结论。\n\n## 附录：分析图表\n\n特别口径说明。\n\n![业务图](chart.png)'

    assert inject(markdown, ['chart.png']) == markdown


def test_missing_chart_is_inserted_once_and_second_pass_is_identical(inject, tmp_path):
    first, missing = chart(tmp_path, 'first.png'), chart(tmp_path, 'missing.png')
    markdown = f'# 报告\n\n原图说明。\n\n![作者图题]({first})\n\n缺失图的业务解释。'

    completed = inject(markdown, [first.name, missing.name, missing.name])

    assert completed.count('![') == 2
    assert completed.count('如下图所示') == 1
    assert '缺失图的业务解释。' in completed
    assert inject(completed, [first.name, missing.name]) == completed


def test_plain_link_or_code_example_does_not_count_as_embedded_chart(inject):
    markdown = '# 报告\n\n[下载原图](chart.png)\n\n```markdown\n![示例](chart.png)\n```'

    completed = inject(markdown, ['chart.png'])

    assert completed.count('如下图所示') == 1
    assert '[下载原图](chart.png)' in completed
    assert '```markdown\n![示例](chart.png)\n```' in completed


def test_real_path_identity_keeps_different_images_with_the_same_basename(inject, tmp_path):
    generated = tmp_path / 'rfg' / 'session' / 'generated'
    local, other = chart(generated, 'chart.png'), chart(tmp_path / 'other', 'chart.png')
    markdown = f'# 报告\n\n![另一个实际文件]({other})'

    completed = inject(markdown, [local.name], generated_dir=generated)

    assert completed.count('![') == 2
    assert str(other) in completed
    assert completed.endswith('](chart.png)')


def test_encoded_same_session_url_maps_to_exact_generated_asset(inject, tmp_path):
    generated = tmp_path / 'rfg' / 'session' / 'generated'
    path = chart(generated)
    reference = '/workspace-files/rfg/session/generated/' + quote(path.name) + '?download=1#view'
    markdown = f'# 报告\n\n![原中文图题]({reference})'

    assert inject(markdown, [path.name], generated_dir=generated) == markdown


@pytest.mark.parametrize('style', ['https', 'protocol_relative', 'remote_file'])
def test_remote_host_cannot_suppress_local_chart_with_matching_path(inject, tmp_path, style):
    generated = tmp_path / 'rfg' / 'session' / 'generated'
    path = chart(generated, 'chart.png')
    references = {
        'https': 'https://example.invalid/workspace-files/rfg/session/generated/chart.png',
        'protocol_relative': '//example.invalid/workspace-files/rfg/session/generated/chart.png',
        'remote_file': f'file://example.invalid{path}',
    }
    markdown = f'# 报告\n\n![外部图片]({references[style]})'

    completed = inject(markdown, [path.name], generated_dir=generated)

    assert completed.count('![') == 2
    assert references[style] in completed


@pytest.mark.parametrize('style', ['extra_workspace_directory', 'other_local_absolute'])
def test_extra_directory_prefix_cannot_alias_current_chart(inject, tmp_path, style):
    generated = tmp_path / 'rfg' / 'session' / 'generated'
    path = chart(generated, 'chart.png')
    references = {
        'extra_workspace_directory': '/workspace-files/other/rfg/session/generated/chart.png',
        'other_local_absolute': 'http://localhost:4000/other/rfg/session/generated/chart.png',
    }
    markdown = f'# 报告\n\n![其他目录图片]({references[style]})'

    completed = inject(markdown, [path.name], generated_dir=generated)

    assert completed.count('![') == 2
    assert references[style] in completed


def test_pdf_contains_each_authored_business_chart_once_after_completion(inject, tmp_path):
    paths = [chart(tmp_path, name + '.png', (index * 60, 100, 200))
             for index, name in enumerate(('concentration', 'profile', 'maturity'))]
    markdown = '# 进口业务分析\n\n' + '\n\n'.join(
        f'图{index + 1}：业务图表与完整业务解释。\n![业务图{index + 1}]({path})'
        for index, path in enumerate(paths))
    completed = inject(markdown, [path.name for path in paths])
    output = tmp_path / 'report.pdf'

    assert generate_pdf(completed, str(output), add_table_of_contents=False)

    reader = PdfReader(output)
    draws = []
    for page in reader.pages:
        objects = page.get('/Resources', {}).get('/XObject', {})
        for operands, operation in ContentStream(page['/Contents'], reader).operations:
            if operation == b'Do':
                image = objects[operands[0]].get_object()
                if (image.get('/Width'), image.get('/Height')) == (80, 40):
                    draws.append(operands[0])
    assert len(draws) == 3
