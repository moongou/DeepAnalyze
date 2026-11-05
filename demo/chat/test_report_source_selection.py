"""Current-run PDF/Markdown pairs outrank auxiliary rendering Markdown."""
import ast
import os
from pathlib import Path
from typing import Dict, List, Optional

import pytest


@pytest.fixture
def reports():
    names = {'_report_file_fingerprint', '_collect_generated_report_snapshot',
             '_produced_report_names', '_select_best_generated_report_markdown'}
    functions = [node for node in ast.parse(Path(__file__).with_name('backend.py').read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = {'Path': Path, 'Dict': Dict, 'List': List, 'Optional': Optional}
    module = ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[]))
    exec(compile(module, 'real-report-source-selection', 'exec'), namespace)
    return namespace


def write(directory, name, content, modified):
    path = directory / name
    path.write_text(content)
    os.utime(path, (modified, modified))
    return path


def select(reports, directory, before):
    current = reports['_collect_generated_report_snapshot'](directory)
    produced = reports['_produced_report_names'](current, before, 'pdf')
    return reports['_select_best_generated_report_markdown'](
        directory, before.get('md', {}), produced_pdf_names=produced)


def test_final_pdf_uses_matching_formal_markdown_not_newer_english_helper(reports, tmp_path):
    before = reports['_collect_generated_report_snapshot'](tmp_path)
    write(tmp_path, '全国各省进口企业行为特征与风险研判报告.md', '# 初稿', 10)
    formal = write(tmp_path, '全国各省进口企业行为特征与风险研判报告_终版.md', '# 终版\n\n真实业务正文。', 20)
    write(tmp_path, '_report_for_pdf.md', '# 辅助渲染来源\n\n' + '更多辅助文字。' * 10, 40)
    write(tmp_path, '全国各省进口企业行为特征与风险研判报告.pdf', 'draft pdf', 15)
    write(tmp_path, formal.with_suffix('.pdf').name, 'final pdf', 30)

    chosen = select(reports, tmp_path, before)

    assert chosen == formal
    assert chosen.read_text() == '# 终版\n\n真实业务正文。'
    assert '_report_for_pdf.md' in {path.name for path in tmp_path.iterdir()}


def test_unchanged_same_stem_markdown_is_never_rewritten_for_new_pdf(reports, tmp_path):
    old = write(tmp_path, '正式报告.md', '# 旧运行报告', 10)
    before = reports['_collect_generated_report_snapshot'](tmp_path)
    write(tmp_path, '正式报告.pdf', 'new pdf', 20)
    helper = write(tmp_path, '_report_for_pdf.md', '# 本次辅助报告', 30)

    assert select(reports, tmp_path, before) == helper
    assert old.read_text() == '# 旧运行报告'


def test_old_pdf_with_later_timestamp_cannot_select_its_matching_markdown(reports, tmp_path):
    write(tmp_path, '旧报告.pdf', 'old pdf', 500)
    before = reports['_collect_generated_report_snapshot'](tmp_path)
    write(tmp_path, '旧报告.md', '# 本次其他说明', 40)
    formal = write(tmp_path, '当前正式报告.md', '# 当前正式报告', 20)
    write(tmp_path, '当前正式报告.pdf', 'current pdf', 30)
    write(tmp_path, '_report_for_pdf.md', '# 辅助报告', 60)

    assert select(reports, tmp_path, before) == formal


def test_modified_same_stem_markdown_is_eligible_for_current_pdf(reports, tmp_path):
    formal = write(tmp_path, '正式报告.md', '# 原有版本', 10)
    before = reports['_collect_generated_report_snapshot'](tmp_path)
    write(tmp_path, formal.name, '# 本次修订版', 20)
    write(tmp_path, '正式报告.pdf', 'new pdf', 30)
    write(tmp_path, '_report_for_pdf.md', '# 辅助报告', 40)

    assert select(reports, tmp_path, before) == formal


@pytest.mark.parametrize('new_pdf', [False, True])
def test_missing_pair_keeps_existing_fallback_strategy(reports, tmp_path, new_pdf):
    before = reports['_collect_generated_report_snapshot'](tmp_path)
    write(tmp_path, '业务结果.md', '# 业务正文', 20)
    preferred = write(tmp_path, 'current_report.md', '# 原候选策略', 10)
    if new_pdf:
        write(tmp_path, '未配对.pdf', 'pdf', 30)

    assert select(reports, tmp_path, before) == preferred


def test_only_latest_current_pdf_pair_is_preferred(reports, tmp_path):
    before = reports['_collect_generated_report_snapshot'](tmp_path)
    write(tmp_path, '早期报告.md', '# 较早正式报告', 10)
    write(tmp_path, '早期报告.pdf', 'earlier pdf', 20)
    write(tmp_path, '最新未配对.pdf', 'latest pdf', 30)
    helper = write(tmp_path, '_report_for_pdf.md', '# 现有兜底报告', 40)

    assert select(reports, tmp_path, before) == helper
