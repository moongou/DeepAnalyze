"""Replace model completion claims without changing unrelated report sections."""
import pytest

from analysis_task_runtime import replace_task_coverage


COVERAGE = '## 任务完成情况（系统验收）\n\n| 自定义要求 | 待验收 | 缺少交付证据 |'


def test_plain_numbered_report_replaces_claim_and_old_appendix_preserving_summary():
    # Anonymous version of the real report's chapter 9–12 structure and appended ledger.
    report = ('九、数据特点与局限\n\n保留数据范围与样本边界。\n\n'
              '十、建议与下一步\n\n保留后续建议。\n\n'
              '十一、任务完成情况\n\n基础分析、自定义分析和最终报告：均已全部完成。\n\n'
              '十二、分析小结\n\n保留业务结论与分析限制。\n\n'
              '## 任务完成情况（系统验收）\n\n旧验收表\n')
    result = replace_task_coverage(report, COVERAGE)
    assert '均已全部完成' not in result and '旧验收表' not in result
    assert '保留数据范围与样本边界。' in result and '保留后续建议。' in result
    assert '十二、分析小结\n\n保留业务结论与分析限制。' in result
    assert result.count('任务完成情况（系统验收）') == 1
    assert replace_task_coverage(result, COVERAGE) == result


@pytest.mark.parametrize('opening,following', [
    ('十一、任务完成情况', '十二、分析小结'),
    ('11、任务验收情况', '12、分析小结'),
    ('11. 任务完成情况', '12. 分析小结'),
    ('11．任务完成情况（模型自述）', '12．分析小结'),
])
def test_numbered_completion_section_has_explicit_following_boundary(opening, following):
    report = f'# 报告\n\n前文。\n\n{opening}\n\n不可信完成声明。\n\n{following}\n\n后续业务正文。\n'
    result = replace_task_coverage(report, COVERAGE)
    assert '不可信完成声明。' not in result
    assert '前文。' in result and following + '\n\n后续业务正文。' in result


@pytest.mark.parametrize('paragraph', [
    '本文在任务完成情况中记录样本边界，不代表业务验收通过。',
    '十一、任务完成情况仍须结合数据质量审阅，这是分析正文而非章节标题。',
    '11、任务完成情况说明：此处介绍方法，并非完成声明。',
    '2026、任务完成情况',
])
def test_ordinary_paragraphs_mentioning_completion_remain_unchanged(paragraph):
    report = '# 业务报告\n\n' + paragraph + '\n\n## 分析结论\n保留正文。\n'
    result = replace_task_coverage(report, COVERAGE)
    assert report.rstrip() in result


def test_numbered_completion_section_at_end_replaces_only_that_section():
    report = '十、局限\n\n保留局限。\n\n十一、任务完成情况\n\n未经核验的完成声明。\n'
    result = replace_task_coverage(report, COVERAGE)
    assert '保留局限。' in result and '未经核验的完成声明。' not in result
    assert result.count(COVERAGE) == 1


def test_completion_title_in_fenced_example_remains_ordinary_content():
    report = '# 报告格式说明\n\n```text\n十一、任务完成情况\n例子不是实际完成声明\n```\n\n## 说明\n保留。\n'
    assert report.rstrip() in replace_task_coverage(report, COVERAGE)


@pytest.mark.parametrize('opening,following,items', [
    ('十一、任务完成情况', '十二、分析小结', '1. 所有任务已完成。\n2. 自定义要求已全部交付。'),
    ('11. 任务完成情况', '12. 分析小结', '1. 所有任务已完成。\n2. 自定义要求已全部交付。'),
    ('十一、任务完成情况', '十二、分析小结', '一、所有任务已完成。\n二、自定义要求已全部交付。'),
])
def test_internal_numbered_lists_do_not_end_completion_chapter(opening, following, items):
    report = f'# 报告\n\n{opening}\n\n{items}\n\n{following}\n\n保留业务小结。\n'
    result = replace_task_coverage(report, COVERAGE)
    assert '所有任务已完成。' not in result and '自定义要求已全部交付。' not in result
    assert following + '\n\n保留业务小结。' in result
    assert replace_task_coverage(result, COVERAGE) == result


def test_markdown_completion_lists_are_replaced_until_next_markdown_section():
    report = ('## 任务完成情况\n\n1. 自定义任务已经完成。\n2. 全部报告已经交付。\n\n'
              '## 分析小结\n保留真正分析。\n')
    result = replace_task_coverage(report, COVERAGE)
    assert '自定义任务已经完成。' not in result and '全部报告已经交付。' not in result
    assert '## 分析小结\n保留真正分析。' in result
    assert result.rstrip().endswith(COVERAGE)
    assert replace_task_coverage(result, COVERAGE) == result
