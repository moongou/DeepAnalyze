"""Compatibility shim for analysis code that imports markdown2pdf.

This project routes PDF generation through pdf_utils rather than the external
markdown2pdf package. The shim keeps generated analysis code from failing with
ModuleNotFoundError and bridges the common API patterns onto the built-in PDF
exporter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from pdf_utils import generate_pdf


@dataclass
class Section:
    text: str = ""
    root: str = ""
    paper_size: str = "A4"
    extras: dict = field(default_factory=dict)

    def __init__(self, text: str = "", root: str = "", paper_size: str = "A4", **kwargs):
        self.text = str(text or "")
        self.root = str(root or "")
        self.paper_size = str(paper_size or "A4")
        self.extras = dict(kwargs or {})


class MarkdownPdf:
    def __init__(self, toc_level: int = 0, title: Optional[str] = None, author: Optional[str] = None, **kwargs):
        self.toc_level = toc_level
        self.title = title
        self.author = author
        self.options = dict(kwargs or {})
        self._sections: list[Section] = []

    @property
    def sections(self) -> list[Section]:
        return self._sections

    def add_section(self, section: Section | str) -> None:
        if isinstance(section, Section):
            self._sections.append(section)
            return
        self._sections.append(Section(str(section or "")))

    def _merged_markdown(self) -> str:
        return "\n\n".join(section.text for section in self._sections if str(section.text or "").strip()).strip()

    def convert(self, output_path: str | Path) -> str:
        merged_markdown = self._merged_markdown()
        if not merged_markdown:
            raise ValueError("markdown2pdf shim requires at least one section with markdown content")
        destination = Path(output_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        ok = generate_pdf(merged_markdown, str(destination), title=self.title or None, author=self.author or None)
        if not ok:
            raise RuntimeError(f"markdown2pdf shim failed to generate PDF: {destination}")
        return str(destination)

    def save(self, output_path: str | Path) -> str:
        return self.convert(output_path)


def convert(markdown: str, output_path: str | Path, title: Optional[str] = None, author: Optional[str] = None, **kwargs) -> str:
    pdf = MarkdownPdf(title=title, author=author, **kwargs)
    pdf.add_section(Section(markdown))
    return pdf.convert(output_path)


def convert_file(input_path: str | Path, output_path: str | Path | None = None, title: Optional[str] = None, author: Optional[str] = None, **kwargs) -> str:
    source = Path(input_path).expanduser().resolve()
    if not source.exists() or not source.is_file():
        raise FileNotFoundError(f"markdown2pdf shim input not found: {source}")
    destination = Path(output_path).expanduser().resolve() if output_path else source.with_suffix(".pdf")
    return convert(source.read_text(encoding="utf-8", errors="replace"), destination, title=title, author=author, **kwargs)


def convert_sections(sections: Iterable[Section | str], output_path: str | Path, title: Optional[str] = None, author: Optional[str] = None, **kwargs) -> str:
    pdf = MarkdownPdf(title=title, author=author, **kwargs)
    for section in sections:
        pdf.add_section(section)
    return pdf.convert(output_path)


__all__ = ["MarkdownPdf", "Section", "convert", "convert_file", "convert_sections"]