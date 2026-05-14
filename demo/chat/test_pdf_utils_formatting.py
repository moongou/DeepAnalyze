from pathlib import Path
import sys


CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parents[1]

for candidate in (CURRENT_DIR, REPO_ROOT):
    candidate_str = str(candidate)
    if candidate_str not in sys.path:
        sys.path.insert(0, candidate_str)

from pdf_utils import _paragraph_safe_text, _split_cover_note_blocks, clean_inline_markdown


def test_clean_inline_markdown_removes_redundant_cjk_spacing() -> None:
    sample = (
        "本报告基于海关数据库中申报关区代码为 `4200`（广东关区）的进口记录，共分析 **1253 条** "
        "进口申报数据，时间跨度为 **2024年1月至2026年5月**。分析内容包括进口商品分布、时间分布及企业行为特征。"
    )

    assert clean_inline_markdown(sample) == (
        "本报告基于海关数据库中申报关区代码为4200（广东关区）的进口记录，共分析1253条"
        "进口申报数据，时间跨度为2024年1月至2026年5月。分析内容包括进口商品分布、时间分布及企业行为特征。"
    )


def test_cover_task_items_preserve_numbered_dot_style() -> None:
    cover_note = """
    本报告围绕用户提出的分析目标开展分析。
    分析开始后，用户选择了 TaskTree 的以下任务：
    1、广东省企业识别与数据范围确认；
    2) 进口商品分布分析；
    3．进口时间分布分析；
    """

    blocks = _split_cover_note_blocks(cover_note)
    task_items = [block for block in blocks if block["type"] == "task_item"]

    assert [_paragraph_safe_text(item["text"], preserve_list_marker=True) for item in task_items] == [
        "1. 广东省企业识别与数据范围确认；",
        "2. 进口商品分布分析；",
        "3. 进口时间分布分析；",
    ]