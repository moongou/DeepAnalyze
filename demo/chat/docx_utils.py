"""
DOCX 中文生成工具模块

此模块专门解决 DOCX 文件生成时的中文显示问题：
1. 正确设置中文字体
2. 确保使用 UTF-8 编码
3. 避免乱码问题
"""

import os
import re
import traceback
import logging
from pathlib import Path
from typing import List, Optional

from urllib.parse import unquote, urlparse
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

from font_allowlist import get_allowed_font_manifest, get_preferred_font_name

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def _normalize_asset_reference(asset_ref: str) -> str:
    raw = str(asset_ref or "").strip().strip("'\"")
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme in {"http", "https", "file"}:
        raw = parsed.path or raw
    else:
        raw = raw.split("#", 1)[0].split("?", 1)[0]
    return unquote(raw).strip()


def _resolve_report_asset_path(asset_ref: str, output_path: str) -> Optional[str]:
    normalized_ref = _normalize_asset_reference(asset_ref)
    if not normalized_ref:
        return None
    output_dir = Path(output_path).resolve().parent
    session_dir = output_dir.parent if output_dir.name == "generated" else output_dir
    ref_path = Path(normalized_ref)
    candidates: List[Path] = []

    def add_candidate(path: Path) -> None:
        if path not in candidates:
            candidates.append(path)

    if ref_path.is_absolute():
        add_candidate(ref_path)
    else:
        add_candidate(output_dir / ref_path)
        if output_dir.name == "generated" and ref_path.parts[:1] == ("generated",):
            add_candidate(session_dir / ref_path)
            add_candidate(output_dir / ref_path.name)
        else:
            add_candidate(session_dir / ref_path)
            add_candidate(output_dir / "generated" / ref_path.name)
        add_candidate(output_dir / ref_path.name)
        add_candidate(session_dir / "generated" / ref_path.name)

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return str(candidate.resolve())
        except Exception:
            continue
    file_name = ref_path.name
    if file_name:
        for root in [output_dir, session_dir / "generated", session_dir]:
            try:
                if root.exists() and root.is_dir():
                    found = next(root.rglob(file_name), None)
                    if found and found.is_file():
                        return str(found.resolve())
            except Exception:
                continue
    logger.warning("DOCX 图像解析失败: %s", asset_ref)
    return None

# ==================== 字体配置 ====================
# 使用中央配置模块
try:
    from config import get_fonts_dir
    FONTS_DIR = get_fonts_dir()
except ImportError:
    # 回退到相对路径解析
    _CURRENT_DIR = Path(__file__).parent.resolve()
    _PROJECT_ROOT = _CURRENT_DIR.parent
    FONTS_DIR = _PROJECT_ROOT / "assets" / "fonts"

# 验证字体目录是否存在
if not FONTS_DIR.exists():
    logger.error(f"字体目录不存在: {FONTS_DIR}")
    # 尝试备用路径
    _ALTERNATIVE_FONTS = [
        Path(__file__).parent.parent / "assets" / "fonts",
        Path.home() / "DeepAnalyze" / "assets" / "fonts",
    ]
    for alt_path in _ALTERNATIVE_FONTS:
        if alt_path.exists():
            FONTS_DIR = alt_path
            logger.info(f"使用备用字体目录: {FONTS_DIR}")
            break
    if not FONTS_DIR.exists():
        logger.error("请检查字体文件是否存在于 assets/fonts/ 目录")


def get_font_dir() -> Path:
    """获取字体目录"""
    return FONTS_DIR


def get_chinese_font_path() -> Optional[str]:
    """
    获取可用的中文字体路径

    返回:
        str: 字体文件路径，如果找不到则返回 None
    """
    for item in get_allowed_font_manifest():
        font_path = Path(str(item["path"]))
        if font_path.exists():
            logger.info(f"找到中文字体: {font_path} ({item['description']})")
            return str(font_path.resolve())

    logger.warning(f"未找到中文字体，字体目录: {FONTS_DIR}")
    return None


def create_docx_document() -> tuple[Document, Optional[str]]:
    """
    创建配置好中文字体的 DOCX 文档

    Returns:
        tuple: (doc, font_name) - 文档对象和字体名称
    """
    doc = Document()

    # 获取中文字体路径
    font_path = get_chinese_font_path()
    body_font_name = get_preferred_font_name(role="body", engine="docx")
    heading_font_name = get_preferred_font_name(role="heading", engine="docx") or body_font_name

    # 设置默认样式
    style = doc.styles["Normal"]
    if font_path and body_font_name:
        font_name = body_font_name
        style.font.name = font_name
        rFonts = style._element.get_or_add_rPr().get_or_add_rFonts()
        rFonts.set(qn("w:eastAsia"), font_name)
        style.font.size = Pt(11)
    else:
        font_name = None
        style.font.name = "Arial"

    # 设置标题样式
    for i in range(1, 4):
        heading_style = doc.styles[f"Heading {i}"]
        if heading_font_name:
            heading_style.font.name = heading_font_name
            rFonts = heading_style._element.get_or_add_rPr().get_or_add_rFonts()
            rFonts.set(qn("w:eastAsia"), heading_font_name)
            heading_style.font.bold = True

            # 设置字号
            if i == 1:
                heading_style.font.size = Pt(16)
            elif i == 2:
                heading_style.font.size = Pt(14)
            else:
                heading_style.font.size = Pt(12)

    return doc, font_name


def clean_md_text_for_docx(md_text: str) -> str:
    """
    清理 Markdown 文本，移除 DOCX 不支持的标记

    Args:
        md_text: 原始 Markdown 文本

    Returns:
        str: 清理后的文本
    """
    if not md_text:
        return ""

    # 移除 \newpage 标记
    text = re.sub(r'\\newpage', '', md_text)
    # 移除 LaTeX 标记
    text = re.sub(r'\\[a-zA-Z]+\{[^}]*\}', '', text)
    # 移除 HTML 注释
    text = re.sub(r'<!--[^>]*-->', '', text)

    return text.strip()


def extract_markdown_blocks(md_text: str) -> list[dict]:
    """
    从 Markdown 文本中提取块结构（包括表格）

    Args:
        md_text: Markdown 格式的文本

    Returns:
        list: 块列表，每个块包含 type 和 content
    """
    if not md_text:
        return []

    blocks = []
    lines = md_text.split('\n')
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 跳过空行
        if not stripped:
            i += 1
            continue

        # 图像检测
        img_match = re.match(r'^!\[(.*?)\]\((.*?)\)$', stripped)
        if img_match:
            blocks.append({
                "type": "image",
                "content": img_match.group(2),
                "alt": img_match.group(1),
            })
            i += 1
            continue

        # 表格检测 (Markdown 表格: | col1 | col2 | ...)
        if '|' in stripped and stripped.startswith('|'):
            table_lines = []
            while i < len(lines):
                tline = lines[i].strip()
                if tline.startswith('|') and '|' in tline[1:]:
                    table_lines.append(tline)
                    i += 1
                elif not tline:
                    i += 1
                    break
                else:
                    break

            if len(table_lines) >= 2:
                header_cells = [c.strip() for c in table_lines[0].split('|') if c.strip()]
                data_rows = []
                for tl in table_lines[1:]:
                    if re.match(r'^[\|\s\-:]+$', tl):
                        continue
                    row_cells = [c.strip() for c in tl.split('|') if c.strip()]
                    if row_cells:
                        data_rows.append(row_cells)

                if header_cells and data_rows:
                    blocks.append({
                        "type": "table",
                        "content": {
                            "headers": header_cells,
                            "rows": data_rows
                        },
                    })
                else:
                    blocks.append({
                        "type": "paragraph",
                        "content": '\n'.join(table_lines),
                    })
            continue

        # 一级标题
        if stripped.startswith('# '):
            blocks.append({
                "type": "heading1",
                "content": stripped[2:].strip(),
            })
            i += 1
            continue

        # 二级标题
        if stripped.startswith('## '):
            blocks.append({
                "type": "heading2",
                "content": stripped[3:].strip(),
            })
            i += 1
            continue

        # 三级标题
        if stripped.startswith('### '):
            blocks.append({
                "type": "heading3",
                "content": stripped[4:].strip(),
            })
            i += 1
            continue

        # 列表项
        if stripped.startswith('- ') or stripped.startswith('* ') or re.match(r'^\d+\.\s', stripped):
            list_items = []
            while i < len(lines):
                line = lines[i].strip()
                if line.startswith('- ') or line.startswith('* ') or re.match(r'^\d+\.\s', line):
                    # 移除列表标记
                    content = re.sub(r'^[-*]\s+', '', line)
                    content = re.sub(r'^\d+\.\s+', '', content)
                    list_items.append(content)
                    i += 1
                elif not line:
                    i += 1
                    continue
                else:
                    break

            if list_items:
                blocks.append({
                    "type": "list",
                    "content": list_items,
                })
            continue

        # 普通段落
        paragraph_lines = []
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if not stripped or stripped.startswith(('# ', '## ', '### ', '- ', '* ')) or re.match(r'^\d+\.\s', stripped):
                break
            # Also break on table start
            if stripped.startswith('|') and '|' in stripped[1:]:
                break
            # A caption directly followed by an image must remain two blocks.
            if re.match(r'^!\[(.*?)\]\((.*?)\)$', stripped):
                break
            paragraph_lines.append(line)
            i += 1

        if paragraph_lines:
            blocks.append({
                "type": "paragraph",
                "content": '\n'.join(paragraph_lines),
            })

    return blocks


def add_block_to_docx(doc: Document, block: dict, font_name: Optional[str] = None) -> None:
    """
    将块添加到 DOCX 文档

    Args:
        doc: DOCX 文档对象
        block: 块字典
        font_name: 字体名称
    """
    block_type = block["type"]
    content = block["content"]

    if block_type == "heading1":
        p = doc.add_heading(level=1)
        run = p.add_run(content)
        if font_name:
            run.font.name = font_name
            run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)

    elif block_type == "heading2":
        p = doc.add_heading(level=2)
        run = p.add_run(content)
        if font_name:
            run.font.name = font_name
            run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)

    elif block_type == "heading3":
        p = doc.add_heading(level=3)
        run = p.add_run(content)
        if font_name:
            run.font.name = font_name
            run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)

    elif block_type == "image":
        try:
            img_path = content
            # 同样尝试解析路径
            if not os.path.isabs(img_path):
                # 如果是相对路径，尝试在 doc 的保存目录寻找 (如果尚未保存，output_path 会由 generate_docx 传入)
                # 这种情况下，我们假设 images 和 doc 在同一目录或相对
                pass # 路径由调用者处理或由 os.path 决定

            if os.path.exists(img_path):
                from docx.shared import Inches
                doc.add_picture(img_path, width=Inches(6.0)) # 默认宽度 6 英寸
                if block.get("alt"):
                    p = doc.add_paragraph(block["alt"])
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if font_name:
                        for run in p.runs:
                            run.font.name = font_name
                            run.font.italic = True
                            run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)
            else:
                logger.warning(f"DOCX 图像缺失: {img_path}")
                p = doc.add_paragraph(f"[图像缺失: {img_path}]")
        except Exception as e:
            logger.error(f"DOCX 添加图像失败: {e}")

    elif block_type == "paragraph":
        p = doc.add_paragraph(content)
        if font_name:
            for run in p.runs:
                run.font.name = font_name
                run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)

    elif block_type == "table":
        # 使用 python-docx 的原生表格功能渲染 Markdown 表格
        try:
            from docx.shared import Inches, RGBColor
            table_data = content
            headers = table_data.get("headers", [])
            rows = table_data.get("rows", [])

            if headers and rows:
                max_cols = max(len(headers), max(len(r) for r in rows))
                # Normalize
                headers_padded = list(headers) + [''] * (max_cols - len(headers))
                rows_padded = [list(r) + [''] * (max_cols - len(r)) for r in rows]

                table = doc.add_table(rows=1 + len(rows_padded), cols=max_cols)
                table.style = 'Table Grid'

                # Header row
                for j, cell_text in enumerate(headers_padded[:max_cols]):
                    cell = table.rows[0].cells[j]
                    cell.text = cell_text
                    if font_name:
                        for run in cell.paragraphs[0].runs:
                            run.font.name = font_name
                            run.font.bold = True
                            run.font.size = Pt(10)
                            run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)

                # Data rows
                for i_row, row_data in enumerate(rows_padded):
                    for j, cell_text in enumerate(row_data[:max_cols]):
                        cell = table.rows[i_row + 1].cells[j]
                        cell.text = cell_text
                        if font_name:
                            for run in cell.paragraphs[0].runs:
                                run.font.name = font_name
                                run.font.size = Pt(9)
                                run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)

                doc.add_paragraph("")  # spacing after table
        except Exception as e:
            logger.error(f"DOCX 表格渲染失败: {e}")
            p = doc.add_paragraph(str(content))

    elif block_type == "list":
        for item in content:
            p = doc.add_paragraph(f"• {item}", style="List Paragraph")
            if font_name:
                for run in p.runs:
                    run.font.name = font_name
                    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), font_name)


def _extract_headings_from_blocks(blocks: list) -> list:
    """从内容块中提取标题及其层级，用于生成 DOCX 目录"""
    headings: list = []
    for block in blocks:
        block_type = block.get("type", "")
        # 识别各级标题（h1 -> h6 或 heading1 -> heading6）
        if block_type.startswith("heading") or (block_type.startswith("h") and block_type[1:2].isdigit()):
            # 提取级别
            level = 1
            if block_type.startswith("heading"):
                level = int(block_type.replace("heading", "") or "1")
            elif block_type.startswith("h"):
                try:
                    level = int(block_type[1])
                except ValueError:
                    level = 1
            
            content = block.get("content", "")
            if content:
                headings.append({
                    "level": level,
                    "text": content,
                })
    return headings


def _append_docx_toc_field(paragraph, levels: str = "1-5") -> None:
    run = paragraph.add_run()
    fld_char_begin = OxmlElement("w:fldChar")
    fld_char_begin.set(qn("w:fldCharType"), "begin")
    run._r.append(fld_char_begin)

    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = f'TOC \\o "{levels}" \\h \\z \\u'
    run._r.append(instr_text)

    fld_char_separate = OxmlElement("w:fldChar")
    fld_char_separate.set(qn("w:fldCharType"), "separate")
    run._r.append(fld_char_separate)

    placeholder = paragraph.add_run("右键更新目录以显示页码")
    placeholder.italic = True
    placeholder.font.size = Pt(10)

    fld_char_end = OxmlElement("w:fldChar")
    fld_char_end.set(qn("w:fldCharType"), "end")
    paragraph.add_run()._r.append(fld_char_end)


def _generate_docx_toc(doc: Document, headings: list, font_name: Optional[str] = None) -> None:
    """在 DOCX 文档顶部生成可更新目录（Table of Contents）"""
    if not headings:
        return
    
    # 插入目录标题
    toc_title = doc.add_paragraph()
    toc_title_run = toc_title.add_run("目  录")
    toc_title_run.font.size = Pt(16)
    toc_title_run.bold = True
    if font_name:
        toc_title_run.font.name = font_name
        toc_title_run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
    toc_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    toc_field = doc.add_paragraph()
    _append_docx_toc_field(toc_field, levels="1-5")
    for run in toc_field.runs:
        if font_name:
            run.font.name = font_name
            run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
    
    # 在目录后插入分页
    doc.add_page_break()
    logger.info(f"已在文档顶部生成目录，共 {len(headings)} 个条目")


def generate_docx(
    md_text: str,
    output_path: str,
    title: Optional[str] = None,
    add_table_of_contents: bool = True
) -> bool:
    """
    从 Markdown 文本生成 DOCX 文件，包含自动生成的目录

    Args:
        md_text: Markdown 格式的文本内容
        output_path: 输出 DOCX 文件路径
        title: 文档标题（可选）
        add_table_of_contents: 是否生成目录（默认 True）

    Returns:
        bool: 生成成功返回 True，否则返回 False
    """
    try:
        # 确保输出目录存在
        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        logger.info(f"开始生成 DOCX: {output_path}")

        # 1. 创建文档并设置字体
        doc, font_name = create_docx_document()
        if font_name:
            logger.info(f"使用字体: {font_name}")
        else:
            logger.warning("未找到中文字体，DOCX 可能显示乱码")

        # 2. 清理 Markdown 文本
        clean_text = clean_md_text_for_docx(md_text)

        # 3. 提取内容块
        blocks = extract_markdown_blocks(clean_text)
        logger.info(f"提取到 {len(blocks)} 个内容块")

        # 4. 如果需要目录，先提取标题并生成目录
        if add_table_of_contents:
            headings = _extract_headings_from_blocks(blocks)
            if headings:
                _generate_docx_toc(doc, headings, font_name)

        # 5. 添加内容到文档
        for block in blocks:
            if block["type"] == "image":
                img_path = block["content"]
                full_img_path = _resolve_report_asset_path(img_path, output_path)
                if full_img_path:
                    block["content"] = full_img_path
            add_block_to_docx(doc, block, font_name)

        # 6. 保存文档
        doc.save(output_path)

        # 7. 验证生成结果
        if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            file_size = os.path.getsize(output_path) / 1024
            logger.info(f"DOCX 生成成功: {output_path} ({file_size:.1f} KB)")
            return True
        else:
            logger.error(f"DOCX 生成失败: 文件不存在或为空")
            return False

    except Exception as e:
        error_msg = f"DOCX 生成失败: {e}"
        logger.error(error_msg)
        traceback.print_exc()
        return False


def test_docx_generation() -> str:
    """
    测试 DOCX 生成功能

    Returns:
        str: 测试结果路径或错误信息
    """
    import tempfile

    test_md = """# 测试报告

这是一个中文 DOCX 生成测试报告。

## 第一部分：字体测试

以下内容应该使用中文字体显示：

- 仿宋（STFangSong）用于正文
- 黑体（SimHei）用于标题
- 楷体（SimKai）用于强调

### 子测试：样式验证

验证不同级别的标题是否正确显示：

1. 一级标题应该较大且加粗
2. 二级标题应该适中且加粗
3. 三级标题应该较小且加粗

## 第二部分：段落测试

这是一段正常的正文内容，应该使用仿宋字体显示。

这是第二段正文，用于测试段落间距和行距是否正确。

## 第三部分：列表测试

以下是项目列表：

- 项目 1
- 项目 2
- 项目 3

以及编号列表：

1. 第一项
2. 第二项
3. 第三项

# 测试完成

如果以上内容都能正确显示中文，则说明字体设置和 DOCX 生成功能正常。
"""

    # 创建临时测试文件
    temp_dir = tempfile.gettempdir()
    test_output = os.path.join(temp_dir, "test_chinese_docx.docx")

    success = generate_docx(test_md, test_output, title="中文 DOCX 测试报告")

    if success:
        return test_output
    else:
        return "测试失败，请查看日志了解详情"


if __name__ == "__main__":
    print("=" * 60)
    print("开始测试中文 DOCX 生成...")
    print("=" * 60)

    result = test_docx_generation()

    if os.path.exists(result):
        print(f"\n✓ 测试成功！DOCX 已生成: {result}")
        print(f"  文件大小: {os.path.getsize(result) / 1024:.1f} KB")
    else:
        print(f"\n✗ 测试失败: {result}")

    print("=" * 60)
