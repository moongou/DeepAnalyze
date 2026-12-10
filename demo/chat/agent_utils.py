import os
import re
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path

try:
    from .report_filenames import safe_report_filename_stem, validate_report_output_path
except ImportError:
    from report_filenames import safe_report_filename_stem, validate_report_output_path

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
    fallback = Path("/Users/m4max/IdeaProjects/DeepAnalyze/assets/fonts")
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
    return safe_report_filename_stem(title, fallback_stem)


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

    validate_report_output_path(resolved_output_path)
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
        if __package__:
            from .pptx_planner import plan_deck
            from .pptx_renderer import render_deck
        else:
            from pptx_planner import plan_deck
            from pptx_renderer import render_deck
        return render_deck(plan_deck(md_text, output_path, title), output_path, title)
    except ImportError as exc:
        print(f"PPTX 离线组件不可用，请检查镜像依赖完整性：{exc}")
        return False
    except Exception as exc:
        print(f"PPTX 生成失败，原有文件保留：{exc}")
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

# 表目录查询（search_tables、describe_table、related_tables、search_knowledge）按需转给 table_catalog_helper。
# 模型的代码环境已经预先导入这几个函数；模型习惯从 agent_utils 取工具，所以这里也取得到。
_CATALOG_HELPERS = ("search_tables", "describe_table", "related_tables", "search_knowledge")


def __getattr__(name):
    if name in _CATALOG_HELPERS:
        import table_catalog_helper

        return getattr(table_catalog_helper, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
