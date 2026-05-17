import os
import re
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path

# Try to import established utils
try:
    from .pdf_utils import register_chinese_fonts, get_chinese_font_name, generate_pdf as gen_pdf_rl
    from .docx_utils import generate_docx as gen_docx_impl
except (ImportError, ValueError):
    # Fallback for direct execution or different import contexts
    try:
        from pdf_utils import register_chinese_fonts, get_chinese_font_name, generate_pdf as gen_pdf_rl
        from docx_utils import generate_docx as gen_docx_impl
    except ImportError:
        register_chinese_fonts = None
        gen_pdf_rl = None
        gen_docx_impl = None

try:
    from .font_allowlist import get_allowed_font_manifest
except (ImportError, ValueError):
    try:
        from font_allowlist import get_allowed_font_manifest
    except ImportError:
        get_allowed_font_manifest = None

try:
    from .markdown2pdf import MarkdownPdf, Section
except (ImportError, ValueError):
    try:
        from markdown2pdf import MarkdownPdf, Section
    except ImportError:
        MarkdownPdf = None
        Section = None

def get_fonts_dir():
    """Find fonts directory dynamically."""
    # Try using config if available
    try:
        from config import get_fonts_dir as gfd
        return gfd()
    except ImportError:
        pass

    current_dir = Path(__file__).parent.resolve()
    project_root = current_dir
    # If we are in demo/chat/
    if (project_root / "assets").exists():
        return project_root / "assets" / "fonts"

    # Try parent
    project_root = current_dir.parent
    if (project_root / "assets").exists():
        return project_root / "assets" / "fonts"

    # Fallback to absolute known path for this specific environment
    fallback = Path("/Users/m3max/IdeaProjects/DeepAnalyze/assets/fonts")
    if fallback.exists():
        return fallback

    return Path("assets/fonts")

def init_fpdf_chinese():
    """
    Returns an FPDF instance with pre-registered Chinese fonts.
    Solves the 'Undefined font: simhei' issue by ensuring all instances
    have the same registration.
    """
    try:
        from fpdf import FPDF
    except ImportError:
        print("Error: fpdf2 library not installed. Please use 'pip install fpdf2'")
        return None

    pdf = FPDF()
    fonts_dir = get_fonts_dir()

    fonts = []
    if get_allowed_font_manifest is not None:
        for item in get_allowed_font_manifest():
            fonts.append((str(item['family']), str(item['filename'])))

    count = 0
    for font_name, filename in fonts:
        font_path = fonts_dir / filename
        if font_path.exists():
            # Register regular
            pdf.add_font(font_name, '', str(font_path))
            # Register bold (using same file as fallback if dedicated bold doesn't exist)
            pdf.add_font(font_name, 'B', str(font_path))
            count += 1

    if count == 0:
        print(f"Warning: No Chinese fonts found in {fonts_dir}")

    return pdf


def _normalize_report_items(value):
    if value is None:
        return []

    if isinstance(value, (list, tuple, set)):
        normalized = []
        for item in value:
            normalized.extend(_normalize_report_items(item))
        return normalized

    if isinstance(value, dict):
        normalized = []
        for key, item in value.items():
            key_text = str(key or "").strip()
            item_text = str(item or "").strip()
            if key_text and item_text:
                normalized.append(f"- {key_text}：{item_text}")
            elif item_text:
                normalized.append(item_text)
        return normalized

    text = str(value or "").strip()
    return [text] if text else []


GENERIC_REPORT_TITLES = {"analysis report", "auto report", "analysis_report", "分析报告"}


def _extract_markdown_title(md_text):
    match = re.search(r"^\s*#\s+(.+?)\s*$", str(md_text or ""), re.MULTILINE)
    if not match:
        return ""
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    title = re.sub(r"^[#*`\-\s]+|[#*`\-\s]+$", "", title)
    return title.strip()


def _sanitize_report_filename(title, fallback_stem="analysis_report"):
    safe_title = re.sub(r"[\\/:*?\"<>|]+", "_", str(title or "")).strip()
    safe_title = re.sub(r"\s+", "", safe_title)
    return safe_title or fallback_stem


def _timestamped_report_filename(title, fallback_stem="analysis_report"):
    return f"{datetime.now().strftime('%Y%m%d%H%M')}{_sanitize_report_filename(title, fallback_stem)}"


def _append_report_section(sections, title, *values, charts=None):
    content_items = []
    for value in values:
        for item in _normalize_report_items(value):
            if item not in content_items:
                content_items.append(item)

    chart_items = []
    for chart_path in _normalize_report_items(charts):
        if chart_path not in chart_items:
            chart_items.append(chart_path)

    if content_items or chart_items:
        sections.append(
            {
                "title": title,
                "content": content_items,
                "charts": chart_items,
            }
        )


def _build_default_report_sections(report_content):
    synthesized_sections = []
    _append_report_section(
        synthesized_sections,
        "执行摘要",
        report_content.get("executive_summary") or report_content.get("summary"),
    )
    _append_report_section(
        synthesized_sections,
        "研判背景与关键问题",
        report_content.get("objective"),
        report_content.get("problem_definition"),
        report_content.get("analysis_goal"),
    )
    _append_report_section(
        synthesized_sections,
        "数据概览与分析口径",
        report_content.get("data_overview"),
        report_content.get("dataset_overview"),
        report_content.get("data_scope"),
    )
    _append_report_section(
        synthesized_sections,
        "分析路径与验证口径",
        report_content.get("methodology"),
        report_content.get("workflow_summary"),
        report_content.get("stage_summary"),
    )
    _append_report_section(
        synthesized_sections,
        "关键指标与主要发现",
        report_content.get("key_metrics"),
        report_content.get("key_findings"),
        report_content.get("findings"),
        charts=report_content.get("key_charts"),
    )
    _append_report_section(
        synthesized_sections,
        "专题研判与证据追溯",
        report_content.get("detailed_analysis"),
        report_content.get("behavior_analysis"),
        report_content.get("topic_analysis"),
        report_content.get("object_analysis"),
        report_content.get("evidence_chain"),
        charts=report_content.get("analysis_charts"),
    )
    _append_report_section(
        synthesized_sections,
        "图表揭示的变化",
        report_content.get("chart_insights"),
        report_content.get("visual_insights"),
        charts=report_content.get("charts"),
    )
    _append_report_section(
        synthesized_sections,
        "核查建议与行动方向",
        report_content.get("recommendations"),
        report_content.get("suggestions"),
        report_content.get("actions"),
    )
    _append_report_section(
        synthesized_sections,
        "结论边界与下一步",
        report_content.get("conclusion"),
        report_content.get("next_steps"),
        report_content.get("future_work"),
    )
    _append_report_section(
        synthesized_sections,
        "完成的工作与交付清单",
        report_content.get("completion_summary"),
        report_content.get("delivery_summary"),
        report_content.get("work_completed"),
        charts=report_content.get("deliverables"),
    )

    if synthesized_sections:
        return synthesized_sections

    fallback_body = []
    for item in _normalize_report_items(report_content.get("body")):
        if item not in fallback_body:
            fallback_body.append(item)
    for item in _normalize_report_items(report_content.get("content")):
        if item not in fallback_body:
            fallback_body.append(item)
    for item in _normalize_report_items(report_content.get("text")):
        if item not in fallback_body:
            fallback_body.append(item)

    fallback_charts = []
    for item in _normalize_report_items(report_content.get("charts")):
        if item not in fallback_charts:
            fallback_charts.append(item)

    if fallback_body or fallback_charts:
        return [
            {
                "title": "报告正文",
                "content": fallback_body,
                "charts": fallback_charts,
            }
        ]

    return []


def _report_content_to_markdown(report_content):
    if isinstance(report_content, str):
        return report_content, _extract_markdown_title(report_content) or "分析报告"

    if not isinstance(report_content, dict):
        text = str(report_content or "")
        return text, _extract_markdown_title(text) or "分析报告"

    title = str(report_content.get("title") or "分析报告").strip() or "分析报告"
    subtitle = str(report_content.get("subtitle") or "").strip()
    report_date = str(report_content.get("date") or "").strip()
    sections = report_content.get("sections") or []
    if not sections:
        sections = _build_default_report_sections(report_content)

    lines = [f"# {title}"]
    if subtitle:
        lines.extend(["", subtitle])
    if report_date:
        lines.extend(["", f"**日期：** {report_date}"])

    for section in sections:
        if not isinstance(section, dict):
            text = str(section or "").strip()
            if text:
                lines.extend(["", text])
            continue

        section_title = str(section.get("title") or "").strip()
        if section_title:
            lines.extend(["", f"## {section_title}"])

        content_items = []
        for value in (
            section.get("content"),
            section.get("summary"),
            section.get("analysis"),
            section.get("findings"),
            section.get("evidence"),
            section.get("recommendations"),
            section.get("conclusion"),
        ):
            for item in _normalize_report_items(value):
                if item not in content_items:
                    content_items.append(item)
        for item in content_items:
            text = str(item or "").strip()
            if text:
                lines.extend(["", text])

        chart_items = []
        for value in (section.get("charts"), section.get("figures"), section.get("images")):
            for item in _normalize_report_items(value):
                if item not in chart_items:
                    chart_items.append(item)
        for chart_path in chart_items:
            chart_text = str(chart_path or "").strip()
            if chart_text:
                chart_name = os.path.basename(chart_text) or "chart"
                lines.extend(["", f"![{chart_name}]({chart_text})"])

    md_text = "\n".join(lines).strip() + "\n"
    return md_text, title


def _prepare_report_args(md_text=None, output_path=None, title="分析报告", default_filename="analysis_report.pdf", **kwargs):
    report_content = kwargs.pop("report_content", None)
    output_filename = kwargs.pop("output_filename", None)
    output_dir = kwargs.pop("output_dir", None)

    if isinstance(md_text, dict) and report_content is None:
        report_content = md_text
        md_text = None

    if report_content is not None:
        md_text, derived_title = _report_content_to_markdown(report_content)
        if not title or str(title).strip().lower() in GENERIC_REPORT_TITLES:
            title = derived_title

    if md_text and (not title or str(title).strip().lower() in GENERIC_REPORT_TITLES):
        title = _extract_markdown_title(md_text) or "分析报告"

    resolved_output_path = output_path or output_filename
    if not resolved_output_path:
        default_ext = Path(default_filename).suffix or ".pdf"
        resolved_output_path = f"{_timestamped_report_filename(title, Path(default_filename).stem)}{default_ext}"
    if output_dir and not os.path.isabs(resolved_output_path):
        resolved_output_path = os.path.join(output_dir, resolved_output_path)

    output_dirname = os.path.dirname(resolved_output_path)
    if output_dirname:
        os.makedirs(output_dirname, exist_ok=True)

    return str(md_text or ""), resolved_output_path, title


def generate_report_pdf(md_text=None, output_path=None, title="分析报告", **kwargs):
    """
    Generate a PDF report from Markdown text using the best available method.
    Priority: 1. reportlab (via pdf_utils), 2. fpdf2
    """
    md_text, output_path, title = _prepare_report_args(
        md_text,
        output_path,
        title=title,
        default_filename="analysis_report.pdf",
        **kwargs,
    )

    if gen_pdf_rl:
        return gen_pdf_rl(md_text, output_path, title=title)

    # Fallback to FPDF2
    pdf = init_fpdf_chinese()
    if not pdf:
        return False

    pdf.add_page()
    pdf.set_font('SimHei', 'B', 16)
    pdf.cell(0, 10, title, ln=True, align='C')
    pdf.ln(5)

    pdf.set_font('STFangSong', '', 12)
    # Simple markdown-ish to PDF converter for fpdf2
    lines = md_text.split('\n')
    for line in lines:
        if line.startswith('# '):
            pdf.set_font('SimHei', 'B', 16)
            pdf.multi_cell(0, 10, line[2:].strip())
        elif line.startswith('## '):
            pdf.set_font('SimHei', 'B', 14)
            pdf.multi_cell(0, 10, line[3:].strip())
        elif line.startswith('### '):
            pdf.set_font('SimHei', 'B', 12)
            pdf.multi_cell(0, 10, line[4:].strip())
        else:
            pdf.set_font('STFangSong', '', 11)
            pdf.multi_cell(0, 8, line)

    pdf.output(output_path)
    return True


def markdown2pdf(markdown=None, output_path=None, *args, **kwargs):
    """Compatibility wrapper for legacy generated code that imports markdown2pdf from agent_utils."""
    source_path = kwargs.pop("path", None) or kwargs.pop("input_path", None) or kwargs.pop("input", None)
    resolved_output = output_path or kwargs.pop("output", None) or kwargs.pop("destination", None)
    title = kwargs.pop("title", "分析报告")
    report_content = kwargs.pop("report_content", None)

    if args:
        if source_path is None:
            source_path = args[0]
        elif resolved_output is None:
            resolved_output = args[0]
    if len(args) > 1 and resolved_output is None:
        resolved_output = args[1]

    markdown_text = markdown
    if report_content is not None and markdown_text is None:
        markdown_text = report_content

    if markdown_text is None and source_path:
        source_file = Path(str(source_path)).expanduser()
        if not source_file.exists():
            raise FileNotFoundError(f"markdown2pdf input not found: {source_file}")
        markdown_text = source_file.read_text(encoding="utf-8")
        if resolved_output is None:
            resolved_output = str(source_file.with_suffix(".pdf"))

    if markdown_text is None:
        raise ValueError("markdown2pdf requires markdown/report_content or a source path")

    if resolved_output is None:
        safe_title = _sanitize_report_filename(title, "analysis_report")
        resolved_output = f"{safe_title}.pdf"

    success = generate_report_pdf(markdown_text, resolved_output, title=title, **kwargs)
    if not success:
        raise RuntimeError(f"markdown2pdf failed to generate PDF: {resolved_output}")
    return resolved_output


def generate_report_docx(md_text=None, output_path=None, title="分析报告", **kwargs):
    """Generate a DOCX report from Markdown text."""
    md_text, output_path, title = _prepare_report_args(
        md_text,
        output_path,
        title=title,
        default_filename="analysis_report.docx",
        **kwargs,
    )
    if gen_docx_impl:
        return gen_docx_impl(md_text, output_path, title=title)
    return False


def generate_report_pptx(md_text=None, output_path=None, title="分析报告", **kwargs):
    """
    Generate a PPTX report from Markdown text.
    Uses python-pptx with Chinese font support, multi-paragraph formatting, and image embedding.
    """
    md_text, output_path, title = _prepare_report_args(
        md_text,
        output_path,
        title=title,
        default_filename="analysis_report.pptx",
        **kwargs,
    )
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        import re as _re
        from datetime import datetime as _dt

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        # Chinese font configuration
        _font_title = "SimHei"
        _font_body = "STFangSong"

        def _set_run_font(run, font_name, size_pt, bold=False, italic=False, color_rgb=None):
            run.font.size = Pt(size_pt)
            run.font.bold = bold
            run.font.italic = italic
            run.font.name = font_name
            if color_rgb:
                run.font.color.rgb = color_rgb
            try:
                from lxml import etree
                rPr = run._r.get_or_add_rPr()
                ea = etree.SubElement(rPr, '{http://schemas.openxmlformats.org/drawingml/2006/main}ea')
                ea.set('typeface', font_name)
            except Exception:
                pass

        def _add_formatted_text(text_frame, text, font_name, size_pt, color_rgb=None):
            """Add multi-paragraph formatted text to a text frame"""
            lines = text.split('\n')
            first = True
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                if first:
                    p = text_frame.paragraphs[0]
                    first = False
                else:
                    p = text_frame.add_paragraph()
                p.space_after = Pt(4)

                is_bullet = line.startswith('- ') or line.startswith('* ') or line.startswith('• ')
                if is_bullet:
                    line = line.lstrip('-*• ').strip()
                    r = p.add_run()
                    r.text = "• "
                    _set_run_font(r, font_name, size_pt, bold=True, color_rgb=RGBColor(0, 102, 204))
                    r2 = p.add_run()
                    r2.text = line
                    _set_run_font(r2, font_name, size_pt, color_rgb=color_rgb or RGBColor(51, 51, 51))
                elif line.startswith('**') and line.endswith('**'):
                    r = p.add_run()
                    r.text = line.strip('*')
                    _set_run_font(r, font_name, size_pt + 1, bold=True, color_rgb=color_rgb or RGBColor(0, 51, 102))
                else:
                    clean = _re.sub(r'\*\*(.*?)\*\*', r'\1', line)
                    clean = _re.sub(r'\*(.*?)\*', r'\1', clean)
                    clean = _re.sub(r'`(.*?)`', r'\1', clean)
                    clean = _re.sub(r'!\[.*?\]\(.*?\)', '', clean)
                    clean = _re.sub(r'\[([^\]]*)\]\(.*?\)', r'\1', clean)
                    if clean.strip():
                        r = p.add_run()
                        r.text = clean
                        _set_run_font(r, font_name, size_pt, color_rgb=color_rgb or RGBColor(51, 51, 51))

        # === Title slide with styled background ===
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        bg = slide.shapes.add_shape(1, Inches(0), Inches(0), prs.slide_width, Inches(3.5))
        bg.fill.solid()
        bg.fill.fore_color.rgb = RGBColor(0, 51, 102)
        bg.line.fill.background()

        txBox = slide.shapes.add_textbox(Inches(1), Inches(1.0), Inches(11.333), Inches(2))
        tf = txBox.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = title
        _set_run_font(run, _font_title, 36, bold=True, color_rgb=RGBColor(255, 255, 255))

        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        run2 = p2.add_run()
        run2.text = f"DeepAnalyze 智能分析报告 | {_dt.now().strftime('%Y年%m月%d日')}"
        _set_run_font(run2, _font_body, 16, color_rgb=RGBColor(200, 220, 255))

        # Content slides
        raw_sections = _re.split(r'\n(?=#{1,3}\s+)', md_text)
        output_dir = Path(output_path).parent if output_path else None

        for section in raw_sections:
            if not section.strip():
                continue
            lines = section.strip().split('\n')
            sec_title = lines[0].strip().lstrip('#').strip() if lines else "分析内容"
            body = '\n'.join(lines[1:]).strip() if len(lines) > 1 else ""
            if not sec_title and not body:
                continue

            # Extract and find image references
            img_refs = _re.findall(r'!\[.*?\]\((.*?)\)', body)
            embedded_imgs = []
            for ref in img_refs:
                img_name = os.path.basename(ref)
                candidates = [Path(ref)]
                if output_dir:
                    candidates = [
                        output_dir / img_name,
                        output_dir / "generated" / img_name,
                        Path(ref),
                    ]
                for candidate in candidates:
                    if candidate.exists() and candidate.stat().st_size > 1024:
                        embedded_imgs.append(str(candidate))
                        break

            # Clean body text
            clean_body = _re.sub(r'!\[.*?\]\(.*?\)', '', body)
            clean_body = _re.sub(r'\[([^\]]*)\]\(.*?\)', r'\1', clean_body)
            clean_body = clean_body.strip()

            if not clean_body and not embedded_imgs:
                continue

            slide = prs.slides.add_slide(prs.slide_layouts[6])

            # Title bar
            title_bg = slide.shapes.add_shape(1, Inches(0), Inches(0), prs.slide_width, Inches(1.1))
            title_bg.fill.solid()
            title_bg.fill.fore_color.rgb = RGBColor(0, 51, 102)
            title_bg.line.fill.background()

            txBox = slide.shapes.add_textbox(Inches(0.5), Inches(0.15), Inches(12.333), Inches(0.8))
            tf = txBox.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = sec_title[:80]
            _set_run_font(run, _font_title, 24, bold=True, color_rgb=RGBColor(255, 255, 255))

            # Body with optional image
            if embedded_imgs:
                if clean_body:
                    if len(clean_body) > 2000:
                        clean_body = clean_body[:2000] + "\n...(内容已截断)"
                    txBox2 = slide.shapes.add_textbox(Inches(0.5), Inches(1.3), Inches(6.0), Inches(5.8))
                    tf2 = txBox2.text_frame
                    tf2.word_wrap = True
                    _add_formatted_text(tf2, clean_body, _font_body, 12)

                for idx, img in enumerate(embedded_imgs[:2]):
                    try:
                        slide.shapes.add_picture(img, Inches(6.8), Inches(1.3 + idx * 3.0), Inches(5.8), Inches(2.8))
                    except Exception:
                        pass
            elif clean_body:
                if len(clean_body) > 2500:
                    clean_body = clean_body[:2500] + "\n...(内容已截断)"
                txBox2 = slide.shapes.add_textbox(Inches(0.5), Inches(1.3), Inches(12.333), Inches(5.8))
                tf2 = txBox2.text_frame
                tf2.word_wrap = True
                _add_formatted_text(tf2, clean_body, _font_body, 13)

        prs.save(str(output_path))
        return True
    except ImportError:
        print("python-pptx 未安装。请运行: pip install python-pptx")
        return False
    except Exception as e:
        print(f"PPTX 生成失败: {e}")
        return False

def pandas_date_sub(series_or_timestamp, days):
    """
    Safely subtract days from a pandas series or Timestamp.
    Fixes: TypeError: Addition/subtraction of integers and integer-arrays with Timestamp is no longer supported
    """
    try:
        if isinstance(series_or_timestamp, (pd.Series, pd.Index)):
            return series_or_timestamp - pd.Timedelta(days=days)
        elif isinstance(series_or_timestamp, (pd.Timestamp, pd.DatetimeIndex)):
            return series_or_timestamp - pd.Timedelta(days=days)
        else:
            # Fallback for standard datetime
            return series_or_timestamp - timedelta(days=days)
    except Exception as e:
        print(f"Date math error: {e}")
        return series_or_timestamp

def pandas_date_add(series_or_timestamp, days):
    """Safely add days to a pandas series or Timestamp."""
    try:
        if isinstance(series_or_timestamp, (pd.Series, pd.Index)):
            return series_or_timestamp + pd.Timedelta(days=days)
        elif isinstance(series_or_timestamp, (pd.Timestamp, pd.DatetimeIndex)):
            return series_or_timestamp + pd.Timedelta(days=days)
        else:
            return series_or_timestamp + timedelta(days=days)
    except Exception as e:
        print(f"Date math error: {e}")
        return series_or_timestamp
