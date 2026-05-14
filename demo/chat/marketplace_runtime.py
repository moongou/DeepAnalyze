from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from html import unescape
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from pdf_utils import generate_pdf as generate_pdf_module


class MarketplaceRuntimeError(Exception):
    """Raised when a marketplace tool or skill request is invalid or fails."""


TOOL_RUNTIME_IDS = {
    "agent_excel",
    "agent_word",
    "agent_ppt",
    "agent_browser",
    "markdown2pdf",
    "gov-style-pdf-exporter",
}


def _workspace_root(workspace_dir: str) -> Path:
    root = Path(workspace_dir or ".").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _generated_dir(workspace_dir: str) -> Path:
    generated = _workspace_root(workspace_dir) / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    return generated


def _uniquify_path(path: Path) -> Path:
    candidate = path
    index = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        index += 1
    return candidate


def _resolve_workspace_path(workspace_dir: str, path_ref: str, *, must_exist: bool = False) -> Path:
    raw = str(path_ref or "").strip()
    if not raw:
        raise MarketplaceRuntimeError("path is required")

    root = _workspace_root(workspace_dir)
    target = Path(raw)
    if not target.is_absolute():
        target = (root / target).resolve()
    else:
        target = target.resolve()

    if target != root and not str(target).startswith(str(root) + os.sep):
        raise MarketplaceRuntimeError("marketplace runtime paths must stay inside the session workspace")
    if must_exist and not target.exists():
        raise MarketplaceRuntimeError(f"path not found: {raw}")
    return target


def _parse_marketplace_request(code_str: str) -> Dict[str, Any]:
    try:
        payload = json.loads(str(code_str or "").strip())
    except Exception as exc:
        raise MarketplaceRuntimeError(f"marketplace code must be valid JSON: {exc}")

    if not isinstance(payload, dict):
        raise MarketplaceRuntimeError("marketplace code must be a JSON object")

    item_id = str(
        payload.get("id")
        or payload.get("tool_id")
        or payload.get("skill_id")
        or ""
    ).strip()
    if not item_id:
        raise MarketplaceRuntimeError("marketplace request must include id/tool_id/skill_id")

    kind = str(payload.get("kind") or "").strip().lower()
    if item_id in TOOL_RUNTIME_IDS:
        kind = "tool"
    elif not kind:
        if payload.get("skill_id"):
            kind = "skill"
        elif payload.get("tool_id"):
            kind = "tool"

    if not kind:
        kind = "tool" if item_id in TOOL_RUNTIME_IDS else "skill"
    if kind not in {"tool", "skill"}:
        raise MarketplaceRuntimeError("marketplace kind must be either 'tool' or 'skill'")

    normalized = dict(payload)
    normalized["kind"] = kind
    normalized["id"] = item_id
    normalized["action"] = str(payload.get("action") or "").strip().lower()
    return normalized


def _normalize_marketplace_request_args(request: Dict[str, Any]) -> Dict[str, Any]:
    params = request.get("params")
    if not isinstance(params, dict):
        return request

    normalized = dict(params)
    normalized.update(request)
    normalized["params"] = params

    if not str(normalized.get("path") or "").strip():
        for alias in ("input_path", "source_path", "file", "file_path"):
            alias_value = normalized.get(alias)
            if isinstance(alias_value, str) and alias_value.strip():
                normalized["path"] = alias_value.strip()
                break

    if not str(normalized.get("output_path") or "").strip():
        output_value = normalized.get("output")
        if isinstance(output_value, str) and output_value.strip():
            normalized["output_path"] = output_value.strip()

    return normalized


def _installed_tool_index(runtime_context: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    installed = runtime_context.get("installed_marketplace_items") or []
    index: Dict[str, Dict[str, Any]] = {}
    if not isinstance(installed, list):
        return index
    for item in installed:
        if not isinstance(item, dict):
            continue
        if str(item.get("item_type") or "") != "tool":
            continue
        item_id = str(item.get("id") or "").strip()
        if item_id:
            index[item_id] = dict(item)
    return index


def _installed_skill_index(runtime_context: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    installed = runtime_context.get("installed_marketplace_items") or []
    index: Dict[str, Dict[str, Any]] = {}
    if not isinstance(installed, list):
        return index
    for item in installed:
        if not isinstance(item, dict):
            continue
        if str(item.get("item_type") or "") != "skill":
            continue
        item_id = str(item.get("id") or "").strip()
        if item_id:
            index[item_id] = dict(item)
    return index


def _require_enabled_tool(tool_id: str, runtime_context: Dict[str, Any]) -> Dict[str, Any]:
    tool = _installed_tool_index(runtime_context).get(tool_id)
    if not tool:
        raise MarketplaceRuntimeError(f"tool is not installed for current user: {tool_id}")
    if not bool(tool.get("enabled")):
        raise MarketplaceRuntimeError(f"tool is installed but disabled: {tool_id}")
    return tool


def _require_enabled_skill(skill_id: str, runtime_context: Dict[str, Any]) -> Dict[str, Any]:
    skill = _installed_skill_index(runtime_context).get(skill_id)
    if not skill:
        raise MarketplaceRuntimeError(f"skill is not installed for current user: {skill_id}")
    if not bool(skill.get("enabled")):
        raise MarketplaceRuntimeError(f"skill is installed but disabled: {skill_id}")

    integration_status = str(skill.get("integration_status") or "").strip().lower()
    integration_route = str(skill.get("integration_route") or "").strip().lower()
    integration_summary = str(skill.get("integration_summary") or "").strip()

    if integration_status != "ready":
        details = f" ({integration_summary})" if integration_summary else ""
        raise MarketplaceRuntimeError(
            f"skill is installed but not runtime-ready: {skill_id}{details}"
        )

    executable_routes = {"api_marketplace_runtime", "external_skill_reference_executor"}
    if integration_route not in executable_routes:
        raise MarketplaceRuntimeError(
            f"skill is integrated via non-executable route for direct marketplace runtime: {skill_id} ({integration_route or 'unknown'})"
        )

    return skill


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _summarize_table(rows: Iterable[Iterable[Any]], limit: int = 5) -> List[str]:
    lines: List[str] = []
    for index, row in enumerate(rows):
        if index >= limit:
            break
        lines.append(" | ".join(str(item) for item in row))
    return lines


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _excel_output_path(workspace_dir: str, source_path: Optional[Path], explicit_output: Optional[str]) -> Path:
    if explicit_output:
        return _resolve_workspace_path(workspace_dir, explicit_output)
    generated = _generated_dir(workspace_dir)
    if source_path:
        return _uniquify_path(generated / f"{source_path.stem}_edited.xlsx")
    return _uniquify_path(generated / "marketplace_excel.xlsx")


def _run_excel_tool(request: Dict[str, Any], workspace_dir: str) -> str:
    from openpyxl import Workbook, load_workbook

    action = request.get("action") or "describe_workbook"
    source_path = None
    if request.get("path"):
        source_path = _resolve_workspace_path(workspace_dir, str(request.get("path")), must_exist=action == "describe_workbook")

    if action == "describe_workbook":
        if not source_path:
            raise MarketplaceRuntimeError("describe_workbook requires path")
        workbook = load_workbook(source_path, read_only=True, data_only=False)
        summary = {
            "path": str(source_path),
            "sheet_count": len(workbook.sheetnames),
            "sheets": [],
        }
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            headers = [sheet.cell(row=1, column=idx).value for idx in range(1, min(sheet.max_column, 10) + 1)]
            summary["sheets"].append(
                {
                    "name": sheet_name,
                    "rows": sheet.max_row,
                    "columns": sheet.max_column,
                    "headers": headers,
                }
            )
        workbook.close()
        return "[Marketplace OK] tool=agent_excel action=describe_workbook\n" + json.dumps(summary, ensure_ascii=False, indent=2)

    workbook = load_workbook(source_path) if source_path and source_path.exists() else Workbook()
    if action == "edit_cells":
        edits = request.get("edits") or []
        if not isinstance(edits, list) or not edits:
            raise MarketplaceRuntimeError("edit_cells requires a non-empty edits array")
        for edit in edits:
            if not isinstance(edit, dict):
                continue
            sheet_name = str(edit.get("sheet") or workbook.active.title).strip() or workbook.active.title
            sheet = workbook[sheet_name] if sheet_name in workbook.sheetnames else workbook.create_sheet(sheet_name)
            cell_ref = str(edit.get("cell") or "").strip().upper()
            if not re.match(r"^[A-Z]+[1-9][0-9]*$", cell_ref):
                raise MarketplaceRuntimeError(f"invalid Excel cell reference: {cell_ref}")
            sheet[cell_ref] = edit.get("value")
    elif action == "append_rows":
        rows = request.get("rows") or []
        if not isinstance(rows, list) or not rows:
            raise MarketplaceRuntimeError("append_rows requires a non-empty rows array")
        sheet_name = str(request.get("sheet") or workbook.active.title).strip() or workbook.active.title
        sheet = workbook[sheet_name] if sheet_name in workbook.sheetnames else workbook.create_sheet(sheet_name)
        for row in rows:
            if isinstance(row, list):
                sheet.append(row)
            else:
                raise MarketplaceRuntimeError("append_rows currently requires rows to be arrays")
    else:
        raise MarketplaceRuntimeError(f"unsupported agent_excel action: {action}")

    output_path = _excel_output_path(workspace_dir, source_path, request.get("output_path"))
    _ensure_parent(output_path)
    workbook.save(output_path)
    workbook.close()
    return f"[Marketplace OK] tool=agent_excel action={action}\n[Marketplace Output] {output_path.name}"


def _iter_docx_text_targets(doc: Document) -> Iterable[Any]:
    for paragraph in doc.paragraphs:
        yield paragraph
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    yield paragraph


def _word_output_path(workspace_dir: str, source_path: Optional[Path], explicit_output: Optional[str]) -> Path:
    if explicit_output:
        return _resolve_workspace_path(workspace_dir, explicit_output)
    generated = _generated_dir(workspace_dir)
    if source_path:
        return _uniquify_path(generated / f"{source_path.stem}_edited.docx")
    return _uniquify_path(generated / "marketplace_word.docx")


def _run_word_tool(request: Dict[str, Any], workspace_dir: str) -> str:
    from docx import Document

    action = request.get("action") or "append_paragraphs"
    source_path = _resolve_workspace_path(workspace_dir, str(request.get("path")), must_exist=True) if request.get("path") else None

    if action == "describe_document":
        if not source_path:
            raise MarketplaceRuntimeError("describe_document requires path")
        doc = Document(str(source_path))
        non_empty = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        summary = {
            "path": str(source_path),
            "paragraph_count": len(doc.paragraphs),
            "table_count": len(doc.tables),
            "preview": non_empty[:8],
        }
        return "[Marketplace OK] tool=agent_word action=describe_document\n" + json.dumps(summary, ensure_ascii=False, indent=2)

    doc = Document(str(source_path)) if source_path else Document()
    if action == "append_paragraphs":
        paragraphs = request.get("paragraphs") or []
        if isinstance(paragraphs, str):
            paragraphs = [paragraphs]
        if not isinstance(paragraphs, list) or not paragraphs:
            raise MarketplaceRuntimeError("append_paragraphs requires a non-empty paragraphs array")
        for item in paragraphs:
            if isinstance(item, dict):
                text = str(item.get("text") or "").strip()
                heading_level = item.get("heading_level")
                if heading_level:
                    doc.add_heading(text, level=max(1, min(int(heading_level), 9)))
                else:
                    doc.add_paragraph(text)
            else:
                doc.add_paragraph(str(item))
    elif action == "replace_text":
        replacements = request.get("replacements") or []
        if not isinstance(replacements, list) or not replacements:
            raise MarketplaceRuntimeError("replace_text requires a non-empty replacements array")
        for target in _iter_docx_text_targets(doc):
            text = target.text or ""
            new_text = text
            for replacement in replacements:
                if not isinstance(replacement, dict):
                    continue
                old = str(replacement.get("old") or "")
                new = str(replacement.get("new") or "")
                if old:
                    new_text = new_text.replace(old, new)
            if new_text != text:
                target.text = new_text
    else:
        raise MarketplaceRuntimeError(f"unsupported agent_word action: {action}")

    output_path = _word_output_path(workspace_dir, source_path, request.get("output_path"))
    _ensure_parent(output_path)
    doc.save(str(output_path))
    return f"[Marketplace OK] tool=agent_word action={action}\n[Marketplace Output] {output_path.name}"


def _presentation_with_default_slide() -> Presentation:
    from pptx import Presentation

    return Presentation()


def _ppt_output_path(workspace_dir: str, source_path: Optional[Path], explicit_output: Optional[str]) -> Path:
    if explicit_output:
        return _resolve_workspace_path(workspace_dir, explicit_output)
    generated = _generated_dir(workspace_dir)
    if source_path:
        return _uniquify_path(generated / f"{source_path.stem}_edited.pptx")
    return _uniquify_path(generated / "marketplace_presentation.pptx")


def _add_bullet_slide(prs: Presentation, title: str, bullets: List[str]) -> None:
    from pptx.util import Inches

    layout = prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]
    slide = prs.slides.add_slide(layout)
    if getattr(slide.shapes, "title", None) is not None:
        slide.shapes.title.text = title
    if len(slide.placeholders) > 1:
        text_frame = slide.placeholders[1].text_frame
        text_frame.clear()
        for index, bullet in enumerate(bullets):
            paragraph = text_frame.paragraphs[0] if index == 0 else text_frame.add_paragraph()
            paragraph.text = str(bullet)
    else:
        textbox = slide.shapes.add_textbox(Inches(1), Inches(1.8), Inches(8), Inches(4))
        text_frame = textbox.text_frame
        text_frame.text = "\n".join(str(bullet) for bullet in bullets)


def _run_ppt_tool(request: Dict[str, Any], workspace_dir: str) -> str:
    from pptx import Presentation

    action = request.get("action") or "append_slide_bullets"
    source_path = _resolve_workspace_path(workspace_dir, str(request.get("path")), must_exist=True) if request.get("path") else None

    if action == "describe_presentation":
        if not source_path:
            raise MarketplaceRuntimeError("describe_presentation requires path")
        prs = Presentation(str(source_path))
        titles: List[str] = []
        for slide in prs.slides:
            title_text = ""
            if getattr(slide.shapes, "title", None) is not None and slide.shapes.title is not None:
                title_text = slide.shapes.title.text or ""
            titles.append(title_text.strip())
        summary = {
            "path": str(source_path),
            "slide_count": len(prs.slides),
            "titles": titles,
        }
        return "[Marketplace OK] tool=agent_ppt action=describe_presentation\n" + json.dumps(summary, ensure_ascii=False, indent=2)

    prs = Presentation(str(source_path)) if source_path else _presentation_with_default_slide()
    if action == "append_slide_bullets":
        slides = request.get("slides") or []
        if not slides:
            title = str(request.get("title") or "New Slide").strip() or "New Slide"
            bullets = request.get("bullets") or request.get("items") or []
            slides = [{"title": title, "bullets": bullets}]
        if not isinstance(slides, list):
            raise MarketplaceRuntimeError("append_slide_bullets requires slides to be an array")
        for slide_spec in slides:
            if not isinstance(slide_spec, dict):
                continue
            title = str(slide_spec.get("title") or "New Slide").strip() or "New Slide"
            bullets = slide_spec.get("bullets") or []
            if isinstance(bullets, str):
                bullets = [bullets]
            _add_bullet_slide(prs, title, [str(item) for item in bullets])
    elif action == "replace_text":
        replacements = request.get("replacements") or []
        if not isinstance(replacements, list) or not replacements:
            raise MarketplaceRuntimeError("replace_text requires a non-empty replacements array")
        for slide in prs.slides:
            for shape in slide.shapes:
                if not getattr(shape, "has_text_frame", False):
                    continue
                new_text = shape.text or ""
                for replacement in replacements:
                    if not isinstance(replacement, dict):
                        continue
                    old = str(replacement.get("old") or "")
                    new = str(replacement.get("new") or "")
                    if old:
                        new_text = new_text.replace(old, new)
                if new_text != (shape.text or ""):
                    shape.text = new_text
    else:
        raise MarketplaceRuntimeError(f"unsupported agent_ppt action: {action}")

    output_path = _ppt_output_path(workspace_dir, source_path, request.get("output_path"))
    _ensure_parent(output_path)
    prs.save(str(output_path))
    return f"[Marketplace OK] tool=agent_ppt action={action}\n[Marketplace Output] {output_path.name}"


def _browser_output_paths(workspace_dir: str, source_name: str) -> Dict[str, Path]:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", source_name).strip("_") or "page"
    generated = _generated_dir(workspace_dir)
    return {
        "html": _uniquify_path(generated / f"browser_{safe}.html"),
        "md": _uniquify_path(generated / f"browser_{safe}.md"),
    }


def _strip_html_tags(value: str) -> str:
    text = re.sub(r"<script\b.*?</script>", " ", value or "", flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(text)).strip()


def _parse_html_without_bs4(html: str) -> Dict[str, Any]:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
    title = _strip_html_tags(title_match.group(1)) if title_match else ""

    meta_description = ""
    meta_match = re.search(
        r"<meta[^>]+name=[\"']description[\"'][^>]+content=[\"'](.*?)[\"'][^>]*>",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if meta_match:
        meta_description = _strip_html_tags(meta_match.group(1))

    headings = [
        _strip_html_tags(match)
        for match in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", html, flags=re.IGNORECASE | re.DOTALL)[:10]
    ]
    links = []
    for href, body in re.findall(
        r"<a[^>]+href=[\"'](.*?)[\"'][^>]*>(.*?)</a>",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )[:20]:
        links.append({"text": _strip_html_tags(body)[:120], "href": str(href).strip()})

    return {
        "title": title,
        "meta_description": meta_description,
        "headings": headings,
        "links": links,
        "excerpt": _strip_html_tags(html)[:2000],
    }


def _run_browser_tool(request: Dict[str, Any], workspace_dir: str) -> str:
    action = request.get("action") or "inspect"
    if action not in {"inspect", "extract_text"}:
        raise MarketplaceRuntimeError(f"unsupported agent_browser action: {action}")

    raw_url = str(request.get("url") or "").strip()
    raw_path = str(request.get("path") or "").strip()
    html = ""
    source_name = "page"
    if raw_path:
        source_path = _resolve_workspace_path(workspace_dir, raw_path, must_exist=True)
        html = source_path.read_text(encoding="utf-8", errors="replace")
        source_name = source_path.stem
    elif raw_url:
        timeout_sec = int(request.get("timeout_sec") or 30)
        try:
            import requests

            response = requests.get(
                raw_url,
                timeout=timeout_sec,
                headers={"User-Agent": "DeepAnalyzeMarketplaceBrowser/1.0"},
            )
            response.raise_for_status()
            response.encoding = response.encoding or response.apparent_encoding or "utf-8"
            html = response.text
        except ImportError:
            req = urllib.request.Request(raw_url, headers={"User-Agent": "DeepAnalyzeMarketplaceBrowser/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as response:
                raw_bytes = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
                html = raw_bytes.decode(charset, errors="replace")
        source_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_url).strip("_") or "page"
    else:
        raise MarketplaceRuntimeError("agent_browser requires either url or path")

    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "lxml")
        payload = {
            "title": soup.title.string.strip() if soup.title and soup.title.string else "",
            "meta_description": "",
            "headings": [tag.get_text(" ", strip=True) for tag in soup.find_all(["h1", "h2", "h3"], limit=10)],
            "links": [
                {
                    "text": anchor.get_text(" ", strip=True)[:120],
                    "href": str(anchor.get("href") or "").strip(),
                }
                for anchor in soup.find_all("a", href=True, limit=20)
            ],
            "excerpt": re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()[:2000],
        }
        meta_tag = soup.find("meta", attrs={"name": re.compile(r"description", re.IGNORECASE)})
        if meta_tag:
            payload["meta_description"] = str(meta_tag.get("content") or "").strip()
    except ImportError:
        payload = _parse_html_without_bs4(html)

    title = str(payload.get("title") or "")
    meta_description = str(payload.get("meta_description") or "")
    headings = payload.get("headings") or []
    links = payload.get("links") or []
    excerpt = str(payload.get("excerpt") or "")

    artifact_paths = _browser_output_paths(workspace_dir, source_name)
    artifact_paths["html"].write_text(html, encoding="utf-8")
    artifact_paths["md"].write_text(
        "\n".join(
            [
                f"# {title or source_name}",
                "",
                f"- Source: {raw_url or raw_path}",
                f"- Meta description: {meta_description or '(none)'}",
                "",
                "## Headings",
                *(f"- {item}" for item in headings),
                "",
                "## Links",
                *(f"- [{item['text'] or item['href']}]({item['href']})" for item in links),
                "",
                "## Text Excerpt",
                excerpt,
            ]
        ),
        encoding="utf-8",
    )

    return (
        f"[Marketplace OK] tool=agent_browser action={action}\n"
        f"[Marketplace Output] {artifact_paths['md'].name}\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )


def _pdf_output_path(workspace_dir: str, explicit_output: Optional[str], suggested_name: str) -> Path:
    if explicit_output:
        return _resolve_workspace_path(workspace_dir, explicit_output)
    generated = _generated_dir(workspace_dir)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", suggested_name).strip("_") or "report"
    return _uniquify_path(generated / f"{safe_name}.pdf")


def _looks_like_markdown_path_ref(value: str) -> bool:
    candidate = str(value or "").strip()
    if not candidate or "\n" in candidate or "\r" in candidate:
        return False
    if re.match(r"^[a-z]+://", candidate, re.IGNORECASE):
        return False
    lowered = candidate.lower()
    if lowered.endswith((".md", ".markdown", ".txt")):
        return True
    return candidate.startswith(("generated/", "./generated/", "generated\\"))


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


def _extract_markdown_heading_title(markdown_text: str) -> str:
    match = re.search(r"^\s*#\s+(.+?)\s*$", str(markdown_text or ""), re.MULTILINE)
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip().strip("#*`-")


def _derive_markdown_pdf_title(request: Dict[str, Any], markdown_text: str, source_path: Optional[Path]) -> str:
    explicit_title = str(request.get("title") or "").strip()
    if explicit_title and not _looks_like_generated_report_slug(explicit_title):
        return explicit_title

    heading_title = _extract_markdown_heading_title(markdown_text)
    if heading_title and not _looks_like_generated_report_slug(heading_title):
        return heading_title

    if source_path is not None and not _looks_like_generated_report_slug(source_path.stem):
        return source_path.stem

    return "分析报告"


def _latest_generated_markdown(workspace_dir: str) -> Optional[Path]:
    generated = _generated_dir(workspace_dir)
    md_files = [path for path in generated.glob("*.md") if path.is_file()]
    if not md_files:
        return None

    def _score(path: Path) -> tuple[int, float]:
        name = path.name.lower()
        if name.startswith("report_"):
            return (2, path.stat().st_mtime)
        if name.startswith("auto_report"):
            return (1, path.stat().st_mtime)
        return (0, path.stat().st_mtime)

    md_files.sort(key=_score, reverse=True)
    return md_files[0]


def _extract_markdown_input(request: Dict[str, Any], workspace_dir: str) -> tuple[str, Optional[Path]]:
    markdown_text = ""
    source_path: Optional[Path] = None
    deferred_input_path = ""

    for text_key in ("markdown", "content", "text", "body"):
        value = request.get(text_key)
        if isinstance(value, str) and value.strip():
            markdown_text = value
            break

    input_payload = request.get("input")
    if not markdown_text and isinstance(input_payload, str) and input_payload.strip():
        normalized_input = input_payload.strip()
        if _looks_like_markdown_path_ref(normalized_input):
            deferred_input_path = normalized_input
        else:
            markdown_text = normalized_input
    if not markdown_text and isinstance(input_payload, dict):
        for text_key in ("markdown", "content", "text", "body"):
            value = input_payload.get(text_key)
            if isinstance(value, str) and value.strip():
                markdown_text = value
                break

    path_candidates: List[str] = []
    for key in ("path", "markdown_path", "input_path", "source_path", "file", "file_path"):
        value = request.get(key)
        if isinstance(value, str) and value.strip():
            path_candidates.append(value)
    if isinstance(input_payload, dict):
        for key in ("path", "markdown_path", "input_path", "source_path", "file", "file_path"):
            value = input_payload.get(key)
            if isinstance(value, str) and value.strip():
                path_candidates.append(value)
    if deferred_input_path:
        path_candidates.append(deferred_input_path)

    for path_ref in path_candidates:
        try:
            candidate = _resolve_workspace_path(workspace_dir, path_ref, must_exist=True)
        except Exception:
            continue
        if candidate.is_file() and candidate.suffix.lower() in {".md", ".markdown", ".txt"}:
            source_path = candidate
            markdown_text = candidate.read_text(encoding="utf-8", errors="replace")
            break

    if not markdown_text and deferred_input_path and source_path is None:
        markdown_text = deferred_input_path

    if not str(markdown_text or "").strip():
        fallback = _latest_generated_markdown(workspace_dir)
        if fallback is not None:
            source_path = fallback
            markdown_text = fallback.read_text(encoding="utf-8", errors="replace")

    return str(markdown_text or "").strip(), source_path


def _run_markdown_pdf_tool(request: Dict[str, Any], workspace_dir: str) -> str:
    action = request.get("action") or "convert"
    if action not in {"convert", "render", "export"}:
        raise MarketplaceRuntimeError(f"unsupported markdown2pdf action: {action}")

    markdown_text, source_path = _extract_markdown_input(request, workspace_dir)
    if not markdown_text:
        raise MarketplaceRuntimeError(
            "markdown2pdf requires markdown/content/path (or a usable generated markdown in workspace/generated)"
        )

    title = _derive_markdown_pdf_title(request, markdown_text, source_path)

    output_path = _pdf_output_path(
        workspace_dir,
        str(request.get("output_path") or "").strip() or None,
        source_path.stem if source_path is not None else title,
    )
    _ensure_parent(output_path)

    success = generate_pdf_module(
        markdown_text,
        str(output_path),
        title=title,
        author=str(request.get("author") or "").strip() or None,
        keywords=request.get("keywords") if isinstance(request.get("keywords"), list) else None,
        cover_note=str(request.get("cover_note") or "").strip() or None,
    )
    if not success or not output_path.exists() or output_path.stat().st_size <= 0:
        raise MarketplaceRuntimeError("markdown2pdf failed to produce a valid PDF file")

    return f"[Marketplace OK] tool={request['id']} action={action}\n[Marketplace Output] {output_path.name}"


def _tool_dispatch(request: Dict[str, Any], workspace_dir: str) -> str:
    tool_id = request["id"]
    if tool_id == "agent_excel":
        return _run_excel_tool(request, workspace_dir)
    if tool_id == "agent_word":
        return _run_word_tool(request, workspace_dir)
    if tool_id == "agent_ppt":
        return _run_ppt_tool(request, workspace_dir)
    if tool_id == "agent_browser":
        return _run_browser_tool(request, workspace_dir)
    if tool_id in {"markdown2pdf", "gov-style-pdf-exporter"}:
        return _run_markdown_pdf_tool(request, workspace_dir)
    raise MarketplaceRuntimeError(f"unsupported marketplace tool runtime: {tool_id}")


def _extract_json_stdout(stdout: str) -> Any:
    text = str(stdout or "").strip()
    if not text:
        return {}
    candidates = [text]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines:
        candidates.append(lines[-1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except Exception:
            continue
    raise MarketplaceRuntimeError("unable to parse JSON response from API skill runtime bridge")


def _subprocess_skill_bridge(skill_id: str, payload: Dict[str, Any], workspace_dir: str) -> Dict[str, Any]:
    repo_root = Path(__file__).resolve().parents[2]
    api_dir = repo_root / "API"
    bridge_script = f"""
import json
import sys
sys.path.insert(0, {str(api_dir)!r})
sys.path.insert(0, {str(repo_root)!r})
from skill_marketplace_service import skill_marketplace_service
request = json.load(sys.stdin)
result = skill_marketplace_service.run_skill(
    skill_id=request['skill_id'],
    context=request.get('context') or {{}},
    workflow_id=request.get('workflow_id'),
    step_id=request.get('step_id'),
    trace_id=request.get('trace_id'),
)
print(json.dumps(result, ensure_ascii=False))
""".strip()

    completed = subprocess.run(
        [sys.executable, "-c", bridge_script],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=int(payload.get("timeout_sec") or 120),
        cwd=str(repo_root),
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(api_dir), str(repo_root), os.environ.get("PYTHONPATH", "")]).strip(os.pathsep),
        },
    )
    if completed.returncode != 0:
        stderr = (completed.stderr or completed.stdout or "").strip()
        raise MarketplaceRuntimeError(f"API marketplace skill runtime bridge failed: {stderr[:1200]}")
    return _extract_json_stdout(completed.stdout)


def _materialize_skill_artifacts(skill_id: str, run: Dict[str, Any], workspace_dir: str) -> List[Path]:
    generated = _generated_dir(workspace_dir)
    timestamp = int(time.time())
    safe_skill = re.sub(r"[^A-Za-z0-9._-]+", "_", skill_id).strip("_") or "skill"
    json_path = _uniquify_path(generated / f"marketplace_skill_{safe_skill}_{timestamp}.json")
    _write_json(json_path, run)
    artifacts = [json_path]

    output = run.get("output") or {}
    report_markdown = ""
    if isinstance(output, dict):
        report_markdown = str(
            output.get("report_markdown")
            or (output.get("summary") or {}).get("report_markdown")
            or ""
        ).strip()
    if report_markdown:
        md_path = _uniquify_path(generated / f"marketplace_skill_{safe_skill}_{timestamp}.md")
        md_path.write_text(report_markdown, encoding="utf-8")
        artifacts.append(md_path)
    return artifacts


def _run_skill_bridge(request: Dict[str, Any], workspace_dir: str, runtime_context: Dict[str, Any]) -> str:
    bridge_runner = runtime_context.get("skill_bridge_runner")
    skill_context = dict(request.get("context") or {})
    skill_context.setdefault("workspace_dir", workspace_dir)
    skill_context.setdefault("generated_dir", str(_generated_dir(workspace_dir)))
    if runtime_context.get("username"):
        skill_context.setdefault("username", runtime_context.get("username"))
    if runtime_context.get("session_id"):
        skill_context.setdefault("session_id", runtime_context.get("session_id"))
    if runtime_context.get("objective"):
        skill_context.setdefault("objective", runtime_context.get("objective"))
    if runtime_context.get("active_sources"):
        skill_context.setdefault("active_sources", runtime_context.get("active_sources"))

    payload = {
        "skill_id": request["id"],
        "context": skill_context,
        "workflow_id": request.get("workflow_id"),
        "step_id": request.get("step_id") or f"demo-chat-{request['id']}",
        "trace_id": request.get("trace_id") or runtime_context.get("trace_id"),
        "timeout_sec": int(request.get("timeout_sec") or 120),
    }

    if callable(bridge_runner):
        run = bridge_runner(skill_id=request["id"], payload=payload)
    else:
        run = _subprocess_skill_bridge(request["id"], payload, workspace_dir)

    if not isinstance(run, dict):
        raise MarketplaceRuntimeError("API marketplace skill runtime bridge returned a non-object response")

    artifacts = _materialize_skill_artifacts(request["id"], run, workspace_dir)
    output = run.get("output") or {}
    meta = run.get("meta") or {}
    return (
        f"[Marketplace OK] kind=skill id={request['id']}\n"
        f"[Marketplace Run] run_id={run.get('id', '')} status={run.get('status', '')} runtime={run.get('runtime', '')}\n"
        f"[Marketplace Artifact] {', '.join(path.name for path in artifacts)}\n"
        + json.dumps({"output": output, "meta": meta}, ensure_ascii=False, indent=2)
    )


def execute_marketplace_code_safe(
    code_str: str,
    workspace_dir: str,
    runtime_context: Optional[Dict[str, Any]] = None,
) -> str:
    """Execute one marketplace tool or API skill request encoded as JSON."""
    try:
        request = _parse_marketplace_request(code_str)
        request = _normalize_marketplace_request_args(request)
        context = dict(runtime_context or {})
        if request["kind"] == "tool":
            _require_enabled_tool(request["id"], context)
            return _tool_dispatch(request, workspace_dir)
        _require_enabled_skill(request["id"], context)
        return _run_skill_bridge(request, workspace_dir, context)
    except Exception as exc:
        return f"[Marketplace Error]: {str(exc)}"