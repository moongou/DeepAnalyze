"""
PDF 生成工具模块 - 稳定、可复用的中文 PDF 支持

此模块提供了：
1. 字体注册函数 register_chinese_fonts()
2. 样式管理函数 get_chinese_style()
3. PDF 生成封装函数
"""

import os
import sys
import re
import traceback
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from urllib.parse import unquote, urlparse
from xml.sax.saxutils import escape as xml_escape

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Image, Table, TableStyle
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors

from font_allowlist import (
    get_allowed_font_manifest,
    get_fonts_dir_path,
    get_preferred_font_name,
)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class OutlineDocTemplate(SimpleDocTemplate):
    """SimpleDocTemplate with PDF outline/bookmark support for heading flowables."""

    def afterFlowable(self, flowable):  # type: ignore[override]
        anchor = getattr(flowable, "_bookmark_name", "")
        if not anchor:
            return
        title = str(getattr(flowable, "_bookmark_title", "") or anchor)
        level = max(0, int(getattr(flowable, "_bookmark_level", 1) or 1) - 1)
        try:
            self.canv.bookmarkPage(anchor)
            self.canv.addOutlineEntry(title, anchor, level=level, closed=False)
        except Exception as exc:
            logger.debug("PDF 书签写入失败: %s", exc)

# ==================== 字体配置 ====================
FONTS_DIR = get_fonts_dir_path()

AGENT_BRAND_NAME = "观雨"
AGENT_BRAND_FULL = "观雨出口"
AGENT_COVER_MOTTO = "观雨安澜 察微御险"
REPORT_COVER_LOGO_PATH = Path(__file__).resolve().parents[2] / "assets" / "report_cover_logo.jpg"
REPORT_FOOTER_BRAND = "观雨 听风 知天下"


def _format_report_generation_date() -> str:
    now = datetime.now()
    return f"{now.year}年{now.month}月{now.day}日"


def _looks_like_generated_report_slug(title: str) -> bool:
    candidate = re.sub(r"\s+", "", str(title or "")).strip("_-")
    if not candidate:
        return False
    lowered = candidate.lower()
    if lowered in {"report", "analysisreport", "analysis_report", "auto_report", "comparison_report"}:
        return True
    if lowered.startswith(("report_", "auto_report", "analysis_report", "comparison_report")):
        return True
    return bool(
        re.fullmatch(r"[a-z0-9_-]+", candidate)
        and any(token in lowered for token in ("report", "analysis", "import", "export", "compare", "risk"))
    )


def _strip_existing_report_footer_lines(md_text: str) -> str:
    footer_patterns = [
        r"^\*{0,2}\s*报告生成时间[:：].*$",
        r"^\*{0,2}\s*分析工具[:：].*$",
        r"^\*{0,2}\s*海关分析系统[:：].*$",
        r"^\*{0,2}\s*观雨\s*听风\s*知天下\s*\*{0,2}$",
    ]
    cleaned_lines: List[str] = []
    for raw_line in str(md_text or "").splitlines():
        stripped = raw_line.strip()
        if any(re.match(pattern, stripped, re.IGNORECASE) for pattern in footer_patterns):
            continue
        cleaned_lines.append(raw_line.rstrip())

    while cleaned_lines and not cleaned_lines[-1].strip():
        cleaned_lines.pop()
    while cleaned_lines and re.fullmatch(r"[-*_]{3,}", cleaned_lines[-1].strip()):
        cleaned_lines.pop()
        while cleaned_lines and not cleaned_lines[-1].strip():
            cleaned_lines.pop()
    return "\n".join(cleaned_lines).strip()


def _resolve_font_for_role(role: str) -> str:
    if not _REGISTERED_FONTS:
        register_chinese_fonts()
    preferred = get_preferred_font_name(role=role, engine="reportlab", available_names=_REGISTERED_FONTS.keys())
    return preferred or get_chinese_font_name(role=role)

# 字体注册状态缓存
_REGISTERED_FONTS: Dict[str, str] = {}  # font_name -> font_path
_FONT_REGISTRATION_FAILED: List[str] = []  # 注册失败的字体列表


def get_font_path(font_filename: str) -> Optional[str]:
    """获取字体文件的绝对路径"""
    font_path = FONTS_DIR / font_filename
    if font_path.exists():
        return str(font_path.resolve())
    return None


def register_chinese_fonts(force: bool = False) -> Dict[str, str]:
    """
    注册所有可用的中文字体（只注册一次，后续调用返回缓存结果）

    Args:
        force: 是否强制重新注册（默认 False）

    Returns:
        dict: 注册成功的字体字典 {font_name: font_path}
    """
    global _REGISTERED_FONTS, _FONT_REGISTRATION_FAILED

    # 如果已经注册过且非强制模式，直接返回
    if not force and _REGISTERED_FONTS:
        logger.info(f"Fonts already registered: {list(_REGISTERED_FONTS.keys())}")
        return _REGISTERED_FONTS

    if force:
        _REGISTERED_FONTS = {}
        _FONT_REGISTRATION_FAILED = []

    logger.info(f"开始注册中文字体，字体目录: {FONTS_DIR}")

    for item in get_allowed_font_manifest():
        font_name = str(item["family"])
        font_path = str(item["path"])

        try:
            # 使用绝对路径注册字体
            pdfmetrics.registerFont(TTFont(font_name, font_path))
            _REGISTERED_FONTS[font_name] = font_path
            logger.info(f"成功注册字体: {font_name} -> {font_path}")

            # 为粗体、斜体注册变体（如果需要）
            # reportlab 4.x 会自动处理粗体变体
            bold_name = f"{font_name}-Bold"
            if bold_name not in _REGISTERED_FONTS:
                try:
                    pdfmetrics.registerFont(TTFont(bold_name, font_path))
                    _REGISTERED_FONTS[bold_name] = font_path
                    logger.info(f"注册粗体字体: {bold_name}")
                except Exception as e:
                    logger.debug(f"粗体字体注册跳过: {bold_name} - {e}")

        except Exception as e:
            error_msg = f"注册字体 {font_name} 失败: {e}"
            logger.error(error_msg)
            _FONT_REGISTRATION_FAILED.append(font_name)

            # 尝试兼容旧版 reportlab API
            try:
                from reportlab.pdfbase.ttfonts import TTFError
                if isinstance(e, TTFError):
                    logger.error(f"TTF 格式错误: {font_path} 可能不是有效的 TTF 文件")
            except Exception:
                pass

    if not _REGISTERED_FONTS:
        logger.error("所有中文字体注册失败！PDF 将使用默认字体（可能无法显示中文）")

    logger.info(f"字体注册完成: 成功 {len(_REGISTERED_FONTS)} 个，失败 {len(_FONT_REGISTRATION_FAILED)} 个")
    return _REGISTERED_FONTS


def get_chinese_font_name(role: str = "body") -> str:
    """获取可用的中文字体名称，仅从允许清单中选择。"""
    if _REGISTERED_FONTS:
        preferred = get_preferred_font_name(role=role, engine="reportlab", available_names=_REGISTERED_FONTS.keys())
        if preferred:
            return preferred
        return list(_REGISTERED_FONTS.keys())[0]
    return "Helvetica"  # 回退字体


def get_chinese_style(style_type: str = "normal") -> ParagraphStyle:
    """
    获取包含中文字体的段落样式

    Args:
        style_type: 样式类型
            - "normal": 正文样式
            - "heading1": 一级标题
            - "heading2": 二级标题
            - "heading3": 三级标题
            - "list": 列表样式
            - "caption": 图表标题样式

    Returns:
        ParagraphStyle: 配置好的段落样式对象
    """
    # 确保字体已注册
    if not _REGISTERED_FONTS:
        register_chinese_fonts()

    heading_font = _resolve_font_for_role("heading")
    body_font = _resolve_font_for_role("body")
    quote_font = _resolve_font_for_role("quote")
    title_font = _resolve_font_for_role("title")
    styles = getSampleStyleSheet()

    # 样式配置字典
    style_configs = {
        "normal": {
            "name": "ChineseNormal",
            "parent": styles["Normal"],
            "fontName": body_font,
            "fontSize": 12,
            "leading": 20,
            "spaceAfter": 8,
            "firstLineIndent": 24,
            "alignment": 4,
        },
        "heading1": {
            "name": "ChineseHeading1",
            "parent": styles["Heading1"],
            "fontName": title_font,
            "fontSize": 20,
            "leading": 28,
            "spaceAfter": 16,
            "spaceBefore": 10,
            "alignment": 1,
            "bold": True,
            "textColor": colors.HexColor("#111827"),
        },
        "heading2": {
            "name": "ChineseHeading2",
            "parent": styles["Heading2"],
            "fontName": heading_font,
            "fontSize": 15,
            "leading": 22,
            "spaceAfter": 10,
            "spaceBefore": 10,
            "alignment": 0,
            "bold": True,
        },
        "heading3": {
            "name": "ChineseHeading3",
            "parent": styles["Heading3"],
            "fontName": heading_font,
            "fontSize": 13,
            "leading": 18,
            "spaceAfter": 6,
            "spaceBefore": 8,
            "alignment": 0,
            "bold": True,
        },
        "list": {
            "name": "ChineseList",
            "parent": styles["Normal"],
            "fontName": body_font,
            "fontSize": 12,
            "leading": 20,
            "spaceAfter": 6,
            "leftIndent": 20,
        },
        "caption": {
            "name": "ChineseCaption",
            "parent": styles["Normal"],
            "fontName": quote_font,
            "fontSize": 10,
            "leading": 12,
            "spaceAfter": 8,
            "alignment": 1,
            "italic": True,
        },
    }

    config = style_configs.get(style_type, style_configs["normal"])
    style_name = config.pop("name")

    # 检查样式是否已存在，避免重复添加导致错误
    if style_name in styles.byName:
        return styles[style_name]

    # 创建自定义样式（ParagraphStyle 构造函数需要 name 作为第一个参数）
    config["name"] = style_name
    style = ParagraphStyle(**config)

    # 添加到样式表
    styles.add(style)

    return style


def extract_markdown_sections(md_text: str) -> List[Dict[str, Any]]:
    """
    从 Markdown 文本中提取标题、段落块和表格

    Args:
        md_text: Markdown 格式的文本

    Returns:
        list: 提取的块列表，每个块包含 type 和 content
    """
    if not md_text:
        return []

    blocks = []
    lines = md_text.split('\n')
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        stripped = re.sub(r'^[•●▪▫·]\s*', '', stripped)
        stripped = re.sub(r'^(?:[-*]\s+|\d+[.)、]\s+)(?=#{1,6}\s+)', '', stripped)

        # 跳过空行
        if not stripped:
            i += 1
            continue

        # 图像检测 (Markdown 语法: ![alt](path))
        img_match = re.match(r'^!\[(.*?)\]\((.*?)\)$', stripped)
        if img_match:
            alt_text = img_match.group(1)
            img_path = img_match.group(2)
            blocks.append({
                "type": "image",
                "content": img_path,
                "alt": alt_text,
                "raw": line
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
                # Parse table
                header_cells = [c.strip() for c in table_lines[0].split('|') if c.strip()]
                data_rows = []
                for tl in table_lines[1:]:
                    # Skip separator line (|---|---|)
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
                        "raw": '\n'.join(table_lines)
                    })
                else:
                    # Fallback: treat as paragraph
                    blocks.append({
                        "type": "paragraph",
                        "content": '\n'.join(table_lines),
                        "raw": '\n'.join(table_lines)
                    })
            continue

        # 一级标题
        if stripped.startswith('# '):
            blocks.append({
                "type": "heading1",
                "content": stripped[2:].strip(),
                "raw": line
            })
            i += 1
            continue

        # 二级标题
        if stripped.startswith('## '):
            blocks.append({
                "type": "heading2",
                "content": stripped[3:].strip(),
                "raw": line
            })
            i += 1
            continue

        # 三级标题
        if stripped.startswith('### '):
            blocks.append({
                "type": "heading3",
                "content": stripped[4:].strip(),
                "raw": line
            })
            i += 1
            continue

        # 列表项
        if stripped.startswith('- ') or stripped.startswith('* ') or stripped.startswith('1. '):
            list_items = []
            while i < len(lines):
                line = lines[i].strip()
                if line.startswith('- ') or line.startswith('* ') or re.match(r'^\d+\.\s', line):
                    # 移除列表标记
                    content = re.sub(r'^(?:[•●▪▫·]\s*|[-*]\s+|\d+[.)、]\s*)+', '', line)
                    list_items.append(content)
                    i += 1
                elif not line:
                    i += 1
                    continue
                else:
                    break
            blocks.append({
                "type": "list",
                "content": list_items,
                "raw": '\n'.join([lines[j] for j in range(i - len(list_items), i)])
            })
            continue

        # 引用说明块
        if stripped.startswith('>'):
            quote_paragraphs = []
            quote_list_items = []
            raw_quote_lines = []
            while i < len(lines):
                quote_line = lines[i].strip()
                if not quote_line:
                    i += 1
                    break
                if not quote_line.startswith('>'):
                    break
                raw_quote_lines.append(lines[i])
                quote_content = re.sub(r'^>\s*', '', quote_line).strip()
                if quote_content:
                    if quote_content.startswith('- ') or quote_content.startswith('* ') or re.match(r'^\d+[.)、]\s+', quote_content):
                        quote_list_items.append(re.sub(r'^(?:[•●▪▫·]\s*|[-*]\s+|\d+[.)、]\s*)+', '', quote_content))
                    else:
                        quote_paragraphs.append(quote_content)
                i += 1

            if quote_paragraphs:
                blocks.append({
                    "type": "paragraph",
                    "content": '\n'.join(quote_paragraphs),
                    "raw": '\n'.join(raw_quote_lines)
                })
            if quote_list_items:
                blocks.append({
                    "type": "list",
                    "content": quote_list_items,
                    "raw": '\n'.join(raw_quote_lines)
                })
            continue

        # 普通段落
        paragraph_lines = []
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if not stripped or stripped.startswith(('# ', '## ', '### ', '- ', '* ', '1. ')):
                break
            # Also break on table start
            if stripped.startswith('|') and '|' in stripped[1:]:
                break
            # Captions need not be separated from their image by a blank line.
            # Return to the block parser so the image is embedded, not printed as text.
            if re.match(r'^!\[(.*?)\]\((.*?)\)$', stripped):
                break
            paragraph_lines.append(line)
            i += 1

        if paragraph_lines:
            blocks.append({
                "type": "paragraph",
                "content": '\n'.join(paragraph_lines),
                "raw": '\n'.join(paragraph_lines)
            })

    return blocks


def clean_md_text(md_text: str) -> str:
    """
    清理 Markdown 文本，移除 PDF 不支持的标记

    Args:
        md_text: 原始 Markdown 文本

    Returns:
        str: 清理后的文本
    """
    if not md_text:
        return ""

    # 移除 \newpage 标记
    text = re.sub(r'\\newpage', '', md_text)
    # 移除其他可能的 LaTeX 标记
    text = re.sub(r'\\[a-zA-Z]+\{[^}]*\}', '', text)
    # 移除 HTML 注释
    text = re.sub(r'<!--[^>]*-->', '', text)
    # 去除图片 Markdown 后紧跟的重复斜体图题，避免 PDF 中同一图题出现两次
    text = re.sub(
        r'(!\[(?P<caption>[^\]]+)\]\([^)]+\))\s*\n\s*\*(?P=caption)\*\s*(?=\n|$)',
        r'\1',
        text,
        flags=re.MULTILINE,
    )

    quote_normalized_lines = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith('>') and re.search(r'\s+(?=>)', stripped):
            quote_normalized_lines.extend(
                part.strip() for part in re.split(r'\s+(?=>)', stripped) if part.strip()
            )
        else:
            quote_normalized_lines.append(raw_line)
    text = "\n".join(quote_normalized_lines)

    normalized_lines = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        stripped = re.sub(r'^[•●▪▫·]\s*', '', stripped)
        stripped = re.sub(r'^(?:[-*]\s+|\d+[.)、]\s+)(?=#{1,6}\s+)', '', stripped)
        if re.match(r'^#{1,6}\s+', stripped):
            normalized_lines.append(stripped)
        else:
            normalized_lines.append(line)

    return "\n".join(normalized_lines).strip()


def clean_inline_markdown(
    text: str,
    preserve_leading_space: bool = False,
    preserve_list_marker: bool = False,
) -> str:
    def _normalize_cjk_spacing(raw_text: str) -> str:
        normalized = str(raw_text or "").replace("\u00A0", " ")
        normalized = re.sub(r'[ \t]+', ' ', normalized)
        normalized = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', normalized)
        normalized = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9@_:/%-])', '', normalized)
        normalized = re.sub(r'(?<=[A-Za-z0-9@_:/%-])\s+(?=[\u4e00-\u9fff])', '', normalized)
        normalized = re.sub(r'([，。！？；：、）】》％%,.;!?])\s+(?=[\u4e00-\u9fffA-Za-z0-9])', r'\1', normalized)
        normalized = re.sub(r'\s+([，。！？；：、）】》％%,.;!?])', r'\1', normalized)
        normalized = re.sub(r'([（【《])\s+', r'\1', normalized)
        return normalized.strip()

    if not text:
        return ""
    cleaned = str(text)
    leading_prefix = ""
    if preserve_leading_space:
        cleaned = cleaned.rstrip()
        prefix_match = re.match(r'^[\u3000\s]+', cleaned)
        if prefix_match:
            leading_prefix = prefix_match.group(0).replace(' ', '\u00A0')
            cleaned = cleaned[len(prefix_match.group(0)):]
    else:
        cleaned = cleaned.strip()
    cleaned = re.sub(r'^[•●▪▫·]\s*', '', cleaned)
    if not preserve_list_marker:
        cleaned = re.sub(r'^(?:[-*]\s+|\d+[.)、．]\s*)+', '', cleaned)
    cleaned = re.sub(r'^#{1,6}\s*', '', cleaned)
    cleaned = re.sub(r'\*\*(.*?)\*\*', r'\1', cleaned)
    cleaned = re.sub(r'(?<!\*)\*(?!\*)(.*?)(?<!\*)\*(?!\*)', r'\1', cleaned)
    cleaned = re.sub(r'`([^`]*)`', r'\1', cleaned)
    cleaned = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', cleaned)
    cleaned = _normalize_cjk_spacing(cleaned)
    cleaned = re.sub(r'([，。！？；：、）】》％%,.;!?])\s+(?=[\u4e00-\u9fffA-Za-z0-9])', r'\1', cleaned)
    cleaned = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', cleaned)
    if preserve_list_marker:
        cleaned = re.sub(r'^(\d+)[.)、．]\s*', r'\1. ', cleaned)
    return f"{leading_prefix}{cleaned.rstrip()}" if preserve_leading_space else cleaned.strip()


def _paragraph_safe_text(
    text: Any,
    preserve_leading_space: bool = False,
    preserve_list_marker: bool = False,
) -> str:
    """Clean text for ReportLab Paragraph while preserving line breaks."""
    cleaned = clean_inline_markdown(
        str(text or ""),
        preserve_leading_space=preserve_leading_space,
        preserve_list_marker=preserve_list_marker,
    )
    cleaned = xml_escape(cleaned, entities={"'": "&apos;", '"': "&quot;"})
    return cleaned.replace("\n", "<br/>")


def _split_cover_note_blocks(cover_note: str) -> List[dict[str, str]]:
    """Split cover-note prose into styled paragraphs instead of relying on literal spaces."""
    blocks: List[dict[str, str]] = []
    for raw_line in str(cover_note or "").splitlines():
        line = str(raw_line or "").strip()
        if not line:
            continue
        normalized = re.sub(r'^[\u3000\s]+', '', line)
        block_type = "task_item" if re.match(r'^\d+[.)、．]\s*', normalized) else "paragraph"
        blocks.append({"type": block_type, "text": normalized})
    return blocks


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
    """Resolve report assets relative to report output without duplicating generated/."""
    normalized_ref = _normalize_asset_reference(asset_ref)
    if not normalized_ref:
        return None

    output_dir = Path(output_path).resolve().parent
    session_dir = output_dir.parent if output_dir.name == "generated" else output_dir
    ref_path = Path(normalized_ref)
    candidates: List[Path] = []

    def add_candidate(path: Path) -> None:
        try:
            if path not in candidates:
                candidates.append(path)
        except Exception:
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

    if ref_path.name:
        add_candidate(output_dir / ref_path.name)
        add_candidate(session_dir / "generated" / ref_path.name)

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return str(candidate.resolve())
        except Exception:
            continue

    search_roots = [output_dir, session_dir / "generated"]
    if output_dir.name == "generated":
        search_roots.append(session_dir)
    file_name = ref_path.name
    if file_name:
        for root in search_roots:
            try:
                if root.exists() and root.is_dir():
                    found = next(root.rglob(file_name), None)
                    if found and found.is_file():
                        return str(found.resolve())
            except Exception:
                continue

    logger.warning(
        "报告图像解析失败: raw=%s normalized=%s candidates=%s",
        asset_ref,
        normalized_ref,
        [str(item) for item in candidates[:8]],
    )
    return None


def _extract_headings_for_toc(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """从内容块中提取标题及其层级，用于生成 PDF 目录（支持 PDF 块格式）"""
    headings: List[Dict[str, Any]] = []
    for block in blocks:
        block_type = block.get("type", "")
        # 识别各级标题（h1 -> h6 或 heading1 -> heading6）
        if block_type.startswith("heading") or (block_type.startswith("h") and block_type[1:2].isdigit()):
            # 提取级别：heading1/h1 -> 1, heading2/h2 -> 2, etc.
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


_HEADING_NUMBER = re.compile(
    r"^(?:第[零〇一二三四五六七八九十百千万\d]+[章节篇部]|"
    r"[（(][零〇一二三四五六七八九十百千万\d]+[）)]|"
    r"[零〇一二三四五六七八九十百千万]+[、．.]|"
    r"\d+(?:\.\d+)+(?=\s)|\d+[、．)]|\d+\.(?=\s)|\d+(?=\s))\s*"
)


def _clean_heading_text(text: str) -> str:
    """Preserve authored section numbers; prose cleanup strips list prefixes."""
    raw = re.sub(r"\*\*|`", "", str(text).strip())
    match = _HEADING_NUMBER.match(raw)
    if match:
        return match.group(0) + clean_inline_markdown(raw[match.end():])
    # A heading such as "3.5%税率" is not a list: shield its numeric prefix
    # from the prose cleaner's list-marker removal without changing that API.
    return clean_inline_markdown("§" + raw)[1:]


def _prepare_toc_entries(headings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    counters = [0, 0, 0, 0, 0, 0]
    used_anchors: Dict[str, int] = {}
    entries: List[Dict[str, Any]] = []
    for index, heading in enumerate(headings):
        level = min(max(int(heading.get("level") or 1), 1), 6)
        counters[level - 1] += 1
        for pos in range(level, len(counters)):
            counters[pos] = 0
        number = ".".join(str(item) for item in counters[:level] if item)
        text = _clean_heading_text(str(heading.get("text") or ""))
        if _HEADING_NUMBER.match(text):
            number = ""
        anchor_seed = re.sub(r"[^A-Za-z0-9_\-]+", "_", text).strip("_") or f"heading_{index + 1}"
        anchor_base = f"toc_{level}_{anchor_seed[:48]}"
        anchor_count = used_anchors.get(anchor_base, 0) + 1
        used_anchors[anchor_base] = anchor_count
        anchor = anchor_base if anchor_count == 1 else f"{anchor_base}_{anchor_count}"
        entries.append({
            **heading,
            "level": level,
            "text": text,
            "number": number,
            "anchor": anchor,
        })
    return entries


def _build_pdf_toc_story(headings: List[Dict[str, Any]], title_font: str = "SimHei") -> List:
    """为 PDF 构建目录段落列表"""
    if not headings:
        return []
    
    toc_story: List = []
    
    # 目录标题
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTOCTitle',
        parent=styles['Heading1'],
        fontSize=16,
        textColor=colors.HexColor('#1F4E78'),
        spaceAfter=20,
        alignment=1,  # center
        fontName=title_font,
    )
    toc_story.append(Paragraph("目  录", title_style))
    toc_story.append(Spacer(1, 0.3 * 72))
    
    # 目录条目（使用缩进和字体大小区分层级）
    for heading in headings:
        level = heading["level"]
        text = heading["text"]
        number = str(heading.get("number") or "").strip()
        anchor = str(heading.get("anchor") or "").strip()
        
        # 根据标题级别设置缩进和字体大小
        if level == 1:
            indent = 0
            font_size = 12
            text_color = colors.HexColor('#1F4E78')
        elif level == 2:
            indent = 28
            font_size = 11
            text_color = colors.HexColor('#2E5C8A')
        else:  # level >= 3
            indent = 56
            font_size = 10
            text_color = colors.HexColor('#4E7BA1')
        
        # 创建目录条目样式
        toc_style = ParagraphStyle(
            f'TOCLevel{level}',
            parent=styles['Normal'],
            fontSize=font_size,
            textColor=text_color,
            leftIndent=indent,
            spaceAfter=6,
            fontName=title_font,
        )
        label = f"{number} {text}" if number else text
        if anchor:
            label = f'<a href="#{xml_escape(anchor)}">{xml_escape(label)}</a>'
        else:
            label = xml_escape(label)
        toc_story.append(Paragraph(label, toc_style))
    
    # 目录后分页
    toc_story.append(PageBreak())
    logger.info(f"已构建 PDF 目录，共 {len(headings)} 个条目")
    
    return toc_story


def generate_pdf(
    md_text: str,
    output_path: str,
    title: Optional[str] = None,
    author: Optional[str] = None,
    keywords: Optional[List[str]] = None,
    cover_note: Optional[str] = None,
    add_table_of_contents: bool = True,
) -> bool:
    """
    从 Markdown 文本生成 PDF 文件，包含自动生成的目录

    Args:
        md_text: Markdown 格式的文本内容
        output_path: 输出 PDF 文件路径
        title: PDF 文档标题（可选）
        author: PDF 文档作者（可选）
        keywords: PDF 关键词列表（可选）
        add_table_of_contents: 是否生成目录（默认 True）

    Returns:
        bool: 生成成功返回 True，否则返回 False
    """
    try:
        # 确保输出目录存在
        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        register_chinese_fonts()
        heading_font = _resolve_font_for_role("heading")
        body_font = _resolve_font_for_role("body")
        title_font = _resolve_font_for_role("title")

        # 初始化 PDF 文档
        doc = OutlineDocTemplate(
            output_path,
            pagesize=A4,
            rightMargin=50,
            leftMargin=50,
            topMargin=50,
            bottomMargin=50,
        )

        # 准备故事（PDF 内容）
        story = []

        # 添加文档元信息
        if title:
            doc.title = title
        if author:
            doc.author = author
        if keywords:
            doc.keywords = keywords

        # 清理 Markdown 文本
        clean_text = _strip_existing_report_footer_lines(clean_md_text(md_text))

        # 提取并处理各个块
        blocks = extract_markdown_sections(clean_text)
        report_title = (title or "").strip()
        if _looks_like_generated_report_slug(report_title):
            report_title = ""
        if not report_title:
            for block in blocks:
                if block.get("type") == "heading1":
                    candidate_title = str(block.get("content") or "").strip()
                    if not _looks_like_generated_report_slug(candidate_title):
                        report_title = candidate_title
                    if report_title:
                        break
        if not report_title:
            report_title = "分析报告"

        if blocks and blocks[0].get("type") == "heading1":
            first_heading = str(blocks[0].get("content") or "").strip()
            if first_heading == report_title or _looks_like_generated_report_slug(first_heading):
                blocks = blocks[1:]

        cover_title_style = ParagraphStyle(
            name="ChineseCoverTitle",
            parent=get_chinese_style("heading1"),
            fontName=title_font,
            fontSize=28,
            leading=34,
            alignment=1,
            textColor=colors.white,
            spaceAfter=12,
        )
        cover_subtitle_style = ParagraphStyle(
            name="ChineseCoverSubtitle",
            parent=get_chinese_style("normal"),
            fontName=heading_font,
            fontSize=12,
            leading=18,
            alignment=1,
            textColor=colors.HexColor("#DCE6F2"),
            spaceAfter=6,
        )
        cover_meta_style = ParagraphStyle(
            name="ChineseCoverMeta",
            parent=get_chinese_style("normal"),
            fontName=body_font,
            fontSize=10,
            leading=14,
            alignment=1,
            textColor=colors.HexColor("#EEF3F8"),
        )
        cover_note_style = ParagraphStyle(
            name="ChineseCoverNote",
            parent=get_chinese_style("normal"),
            fontName=body_font,
            fontSize=12,
            leading=20,
            firstLineIndent=24,
            alignment=0,
            textColor=colors.HexColor("#1F2937"),
            spaceBefore=2,
            spaceAfter=0,
            wordWrap="CJK",
        )
        cover_note_task_style = ParagraphStyle(
            name="ChineseCoverTask",
            parent=cover_note_style,
            firstLineIndent=0,
            leftIndent=48,
            wordWrap="CJK",
        )
        footer_brand_style = ParagraphStyle(
            name="ChineseFooterBrand",
            parent=get_chinese_style("normal"),
            fontName=heading_font,
            fontSize=11,
            leading=16,
            leftIndent=200,
            textColor=colors.HexColor("#1F2937"),
            spaceBefore=14,
            spaceAfter=4,
        )
        footer_time_style = ParagraphStyle(
            name="ChineseFooterTime",
            parent=get_chinese_style("normal"),
            fontName=heading_font,
            fontSize=11,
            leading=16,
            leftIndent=200,
            textColor=colors.HexColor("#1F2937"),
            spaceAfter=0,
        )

        story.append(Spacer(1, A4[1] * 0.16))
        cover_card = Table(
            [[
                Paragraph(report_title, cover_title_style),
            ], [
                Paragraph(AGENT_COVER_MOTTO, cover_subtitle_style),
            ], [
                Paragraph(f"报告生成时间：{_format_report_generation_date()}", cover_meta_style),
            ]],
            colWidths=[doc.width],
        )
        cover_card.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#0F3D66')),
            ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#0F3D66')),
            ('LEFTPADDING', (0, 0), (-1, -1), 28),
            ('RIGHTPADDING', (0, 0), (-1, -1), 28),
            ('TOPPADDING', (0, 0), (-1, -1), 24),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 24),
        ]))
        story.append(cover_card)
        story.append(Spacer(1, 18))
        intro_text = str(cover_note or "").strip() or (
            f"本报告根据用户提出的分析目标和要求，对所选数据源开展分析生成，并整合{AGENT_BRAND_NAME}智能体在聊天区域最终输出的结论内容。"
        )
        cover_note_blocks = _split_cover_note_blocks(intro_text)
        if not cover_note_blocks:
            cover_note_blocks = [{"type": "paragraph", "text": intro_text}]
        for block in cover_note_blocks:
            block_style = cover_note_task_style if block.get("type") == "task_item" else cover_note_style
            story.append(Paragraph(
                _paragraph_safe_text(
                    block.get("text") or "",
                    preserve_list_marker=block.get("type") == "task_item",
                ),
                block_style,
            ))
            story.append(Spacer(1, 4))
        story.append(PageBreak())

        toc_entries: List[Dict[str, Any]] = []
        toc_entry_index = 0
        # 如果需要，生成并添加目录
        if add_table_of_contents:
            toc_entries = _prepare_toc_entries(_extract_headings_for_toc(blocks))
            if toc_entries:
                toc_story = _build_pdf_toc_story(toc_entries, title_font)
                story.extend(toc_story)

        def _append_heading(content_text: str, level: int, style) -> None:
            nonlocal toc_entry_index
            entry = toc_entries[toc_entry_index] if toc_entry_index < len(toc_entries) else None
            toc_entry_index += 1
            display_text = _clean_heading_text(content_text)
            if entry and entry.get("number"):
                display_text = f"{entry.get('number')} {display_text}"
            para = Paragraph(display_text, style)
            if entry and entry.get("anchor"):
                setattr(para, "_bookmark_name", entry.get("anchor"))
                setattr(para, "_bookmark_title", str(entry.get("text") or content_text))
                setattr(para, "_bookmark_level", level)
            story.append(para)

        def _draw_page(canvas, pdf_doc):
            canvas.saveState()
            canvas.setStrokeColor(colors.HexColor('#D7DFE9'))
            canvas.setLineWidth(0.5)
            canvas.line(pdf_doc.leftMargin, A4[1] - 24, A4[0] - pdf_doc.rightMargin, A4[1] - 24)
            canvas.line(pdf_doc.leftMargin, 24, A4[0] - pdf_doc.rightMargin, 24)
            canvas.setFont(body_font, 9)
            canvas.setFillColor(colors.HexColor('#4A5C73'))
            canvas.drawRightString(A4[0] - pdf_doc.rightMargin, 14, f"第 {canvas.getPageNumber()} 页")
            canvas.restoreState()

        def _draw_cover_page(canvas, pdf_doc):
            _draw_page(canvas, pdf_doc)
            if not REPORT_COVER_LOGO_PATH.exists():
                return
            try:
                logo = ImageReader(str(REPORT_COVER_LOGO_PATH))
                logo_width_px, logo_height_px = logo.getSize()
                logo_width = pdf_doc.width / 6
                logo_height = logo_width * (float(logo_height_px) / float(logo_width_px)) if logo_width_px else logo_width
                logo_x = A4[0] - pdf_doc.rightMargin - logo_width
                logo_y = A4[1] - pdf_doc.topMargin - logo_height
                canvas.drawImage(
                    logo,
                    logo_x,
                    logo_y,
                    width=logo_width,
                    height=logo_height,
                    preserveAspectRatio=True,
                    mask='auto',
                )
            except Exception as logo_error:
                logger.warning("封面 logo 渲染失败: %s", logo_error)

        for block in blocks:
            block_type = block["type"]
            content = block["content"]

            if block_type == "heading1":
                style = get_chinese_style("heading1")
                _append_heading(content, 1, style)
                story.append(Spacer(1, 12))

            elif block_type == "heading2":
                style = get_chinese_style("heading2")
                _append_heading(content, 2, style)
                story.append(Spacer(1, 8))

            elif block_type == "heading3":
                style = get_chinese_style("heading3")
                _append_heading(content, 3, style)
                story.append(Spacer(1, 6))

            elif block_type in {"heading4", "heading5", "heading6"}:
                level = int(block_type.replace("heading", "") or "4")
                style = get_chinese_style("normal")
                _append_heading(content, level, style)
                story.append(Spacer(1, 5))

            elif block_type == "image":
                try:
                    # 尝试寻找图像文件
                    img_path = content
                    full_img_path = _resolve_report_asset_path(img_path, output_path)

                    if full_img_path and os.path.exists(full_img_path):
                        img = Image(full_img_path)
                        # 自动缩放图像，兼顾页面宽度与视觉高度，避免“撑满整页”
                        available_width = doc.width * 0.92
                        max_height = A4[1] * 0.43
                        width_ratio = available_width / img.drawWidth if img.drawWidth else 1.0
                        height_ratio = max_height / img.drawHeight if img.drawHeight else 1.0
                        ratio = min(width_ratio, height_ratio, 1.0)
                        img.drawWidth = max(1, img.drawWidth * ratio)
                        img.drawHeight = max(1, img.drawHeight * ratio)
                        img.hAlign = 'CENTER'

                        # 使用卡片容器包裹图像，提升阅读层次感
                        image_card = Table([[img]], colWidths=[doc.width], hAlign='CENTER')
                        image_card.setStyle(TableStyle([
                            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FAFBFD')),
                            ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#D7DFE9')),
                            ('LEFTPADDING', (0, 0), (-1, -1), 10),
                            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                            ('TOPPADDING', (0, 0), (-1, -1), 8),
                            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                        ]))

                        story.append(Spacer(1, 4))
                        story.append(image_card)
                        # 添加图片说明
                        caption_text = (block.get("alt") or Path(full_img_path).stem).strip()
                        if caption_text:
                            caption_style = get_chinese_style("caption")
                            story.append(Paragraph(clean_inline_markdown(caption_text), caption_style))
                        story.append(Spacer(1, 12))
                    else:
                        logger.warning(f"图像文件不存在，跳过: {img_path}")
                        style = get_chinese_style("normal")
                        story.append(Paragraph(f"[图像缺失: {img_path}]", style))
                except Exception as img_err:
                    logger.error(f"处理图像失败: {img_err}")

            elif block_type == "paragraph":
                style = get_chinese_style("normal")
                story.append(Paragraph(clean_inline_markdown(content), style))
                story.append(Spacer(1, 8))

            elif block_type == "table":
                # 使用 reportlab Table 渲染 Markdown 表格
                try:
                    table_data = content
                    headers = table_data.get("headers", [])
                    rows = table_data.get("rows", [])

                    font_name = get_chinese_font_name()

                    # Build table data (header + rows)
                    all_rows = [headers] + rows

                    # Normalize row lengths
                    max_cols = max(len(r) for r in all_rows) if all_rows else 0
                    normalized = []
                    for row in all_rows:
                        padded = list(row) + [''] * (max_cols - len(row))
                        normalized.append(padded[:max_cols])

                    if normalized and max_cols > 0:
                        # Calculate column widths (proportional to page width)
                        available_width = doc.width
                        col_width = available_width / max_cols
                        cell_style = ParagraphStyle(
                            name="ChineseTableCell",
                            parent=get_chinese_style("normal"),
                            fontName=font_name,
                            fontSize=8.5,
                            leading=11,
                            firstLineIndent=0,
                            alignment=0,
                            wordWrap="CJK",
                            splitLongWords=1,
                        )
                        header_style = ParagraphStyle(
                            name="ChineseTableHeader",
                            parent=cell_style,
                            fontName=font_name,
                            fontSize=9,
                            leading=11,
                            alignment=1,
                            textColor=colors.white,
                            wordWrap="CJK",
                            splitLongWords=1,
                        )
                        wrapped_rows = []
                        for row_index, row in enumerate(normalized):
                            row_style = header_style if row_index == 0 else cell_style
                            wrapped_rows.append([
                                Paragraph(_paragraph_safe_text(cell), row_style)
                                for cell in row
                            ])

                        table = Table(wrapped_rows, colWidths=[col_width] * max_cols, repeatRows=1)
                        table.setStyle(TableStyle([
                            ('FONTNAME', (0, 0), (-1, -1), font_name),
                            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
                            ('FONTNAME', (0, 0), (-1, 0), font_name),
                            ('FONTSIZE', (0, 0), (-1, 0), 9),
                            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#003366')),
                            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
                            ('ALIGN', (0, 1), (-1, -1), 'LEFT'),
                            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F0F4F8')]),
                            ('TOPPADDING', (0, 0), (-1, -1), 4),
                            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                            ('LEFTPADDING', (0, 0), (-1, -1), 6),
                            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                        ]))
                        story.append(table)
                        story.append(Spacer(1, 12))
                except Exception as table_err:
                    logger.error(f"表格渲染失败: {table_err}")
                    # Fallback: render as text
                    style = get_chinese_style("normal")
                    raw_text = block.get("raw", str(content))
                    story.append(Paragraph(raw_text.replace('\n', '<br/>'), style))
                    story.append(Spacer(1, 8))

            elif block_type == "list":
                style = get_chinese_style("list")
                for item in content:
                    # 添加列表项标记
                    cleaned_item = clean_inline_markdown(item)
                    if not cleaned_item:
                        continue
                    para_text = f"• {cleaned_item}"
                    story.append(Paragraph(para_text, style))
                    story.append(Spacer(1, 4))
                story.append(Spacer(1, 8))

        story.append(Spacer(1, 12))
        story.append(Paragraph(_paragraph_safe_text(REPORT_FOOTER_BRAND), footer_brand_style))
        story.append(Paragraph(_paragraph_safe_text(f"报告生成时间：{_format_report_generation_date()}"), footer_time_style))

        # 构建 PDF
        doc.build(story, onFirstPage=_draw_cover_page, onLaterPages=_draw_page)

        logger.info(f"PDF 生成成功: {output_path}")
        return True

    except Exception as e:
        error_msg = f"PDF 生成失败: {e}"
        logger.error(error_msg)
        traceback.print_exc()
        return False


def test_pdf_generation() -> str:
    """
    测试 PDF 生成功能

    Returns:
        str: 测试结果路径或错误信息
    """
    import tempfile

    test_md = """# 测试报告

这是一个中文 PDF 生成测试报告。

## 第一部分：字体测试

以下内容应该使用中文字体显示：

- 黑体（SimHei）用于标题
- 仿宋（STFangSong）用于正文
- 楷体（SimKai）用于强调

### 子测试：样式验证

验证不同级别的标题是否正确显示：

1. 一级标题应该较大且居中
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

如果以上内容都能正确显示中文，则说明字体注册和 PDF 生成功能正常。
"""

    # 创建临时测试文件
    temp_dir = tempfile.gettempdir()
    test_output = os.path.join(temp_dir, "test_chinese_pdf.pdf")

    success = generate_pdf(test_md, test_output, title="中文 PDF 测试报告")

    if success:
        return test_output
    else:
        return "测试失败，请查看日志了解详情"


# ==================== 模块加载时自动注册字体（一次性） ====================
# 在模块首次被导入时立即注册所有中文字体，后续调用 register_chinese_fonts()
# 将直接返回缓存结果，避免在每次生成报告时重复执行注册操作。
_startup_fonts = register_chinese_fonts(force=False)
if _startup_fonts:
    logger.info(f"[启动优化] 字体已在模块加载时预注册: {list(_startup_fonts.keys())}")
else:
    logger.warning("[启动优化] 模块加载时未能注册任何中文字体")


if __name__ == "__main__":
    # 运行测试
    print("=" * 60)
    print("开始测试中文 PDF 生成...")
    print("=" * 60)

    result = test_pdf_generation()

    if os.path.exists(result):
        print(f"\n✓ 测试成功！PDF 已生成: {result}")
        print(f"  文件大小: {os.path.getsize(result) / 1024:.1f} KB")
    else:
        print(f"\n✗ 测试失败: {result}")

    print("=" * 60)
