from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


try:
    from config import get_fonts_dir
except ImportError:
    def get_fonts_dir() -> Path:
        current_dir = Path(__file__).resolve().parent
        return current_dir.parent.parent / "assets" / "fonts"


@dataclass(frozen=True)
class AllowedFontSpec:
    key: str
    filename: str
    family: str
    description: str
    roles: tuple[str, ...]
    docx_family: Optional[str] = None


ALLOWED_FONT_SPECS: tuple[AllowedFontSpec, ...] = (
    AllowedFontSpec(
        key="simhei",
        filename="simhei.ttf",
        family="SimHei",
        description="黑体 - 主标题/重点内容",
        roles=("title", "heading", "body"),
        docx_family="SimHei",
    ),
    AllowedFontSpec(
        key="simkai",
        filename="simkai.ttf",
        family="SimKai",
        description="楷体 - 引用/强调",
        roles=("quote", "heading"),
        docx_family="SimKai",
    ),
    AllowedFontSpec(
        key="stfangsong",
        filename="STFangSong.ttf",
        family="STFangSong",
        description="仿宋 - 正文/报告",
        roles=("body", "quote"),
        docx_family="STFangsong",
    ),
    AllowedFontSpec(
        key="stheiti",
        filename="STHeiti.ttf",
        family="STHeiti",
        description="黑体备选",
        roles=("title", "heading"),
        docx_family="STHeiti",
    ),
    AllowedFontSpec(
        key="lisongpro",
        filename="LiSongPro.ttf",
        family="LiSongPro",
        description="宋体风格补充",
        roles=("body", "title"),
        docx_family="LiSongPro",
    ),
)

REJECTED_FONT_FILES: Dict[str, str] = {
    "simfang.ttf": "文件不可用，不纳入允许字体清单",
    "fzbsk.ttf": "文件不可用，不纳入允许字体清单",
}

ROLE_PRIORITY: Dict[str, tuple[str, ...]] = {
    "title": ("SimHei", "STHeiti", "LiSongPro"),
    "heading": ("SimHei", "STHeiti", "LiSongPro"),
    "body": ("STFangSong", "LiSongPro", "SimHei"),
    "quote": ("SimKai", "STFangSong", "SimHei"),
}


def get_fonts_dir_path() -> Path:
    fonts_dir = get_fonts_dir()
    return Path(fonts_dir).resolve()


def list_allowed_font_specs() -> List[AllowedFontSpec]:
    fonts_dir = get_fonts_dir_path()
    return [spec for spec in ALLOWED_FONT_SPECS if (fonts_dir / spec.filename).exists()]


def get_allowed_font_manifest() -> List[Dict[str, Any]]:
    fonts_dir = get_fonts_dir_path()
    manifest: List[Dict[str, Any]] = []
    for spec in ALLOWED_FONT_SPECS:
        font_path = fonts_dir / spec.filename
        if not font_path.exists():
            continue
        manifest.append(
            {
                "key": spec.key,
                "filename": spec.filename,
                "family": spec.family,
                "docx_family": spec.docx_family or spec.family,
                "description": spec.description,
                "roles": list(spec.roles),
                "path": str(font_path.resolve()),
            }
        )
    return manifest


def get_allowed_font_names() -> List[str]:
    return [item["family"] for item in get_allowed_font_manifest()]


def get_allowed_font_files() -> List[str]:
    return [item["filename"] for item in get_allowed_font_manifest()]


def get_font_path_map() -> Dict[str, str]:
    return {item["family"]: item["path"] for item in get_allowed_font_manifest()}


def get_allowed_font_prompt_lines() -> List[str]:
    lines: List[str] = []
    for item in get_allowed_font_manifest():
        docx_note = ""
        if item["docx_family"] != item["family"]:
            docx_note = f"；DOCX 名称 {item['docx_family']}"
        lines.append(
            f"- {item['family']} -> {item['filename']}（{item['description']}{docx_note}）"
        )
    return lines


def get_preferred_font_name(
    role: str = "body",
    engine: str = "reportlab",
    available_names: Optional[Iterable[str]] = None,
) -> Optional[str]:
    available = set(available_names or get_allowed_font_names())
    priority = ROLE_PRIORITY.get(role, ROLE_PRIORITY["body"])
    for family in priority:
        if family in available:
            if engine == "docx":
                for item in get_allowed_font_manifest():
                    if item["family"] == family:
                        return str(item["docx_family"] or item["family"])
            return family
    return None


def register_matplotlib_fonts(font_manager_module: Any) -> Dict[str, str]:
    registered: Dict[str, str] = {}
    for item in get_allowed_font_manifest():
        path = item["path"]
        try:
            font_manager_module.fontManager.addfont(path)
            registered[str(item["family"])] = path
        except Exception:
            continue
    return registered


def build_matplotlib_setup_snippet(font_dir: Optional[str] = None) -> str:
    base_dir = str(font_dir or get_fonts_dir_path())
    allowed_files = repr(get_allowed_font_files())
    allowed_families = repr(get_allowed_font_names())
    return f"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import os

_ALLOWED_FONT_DIR = {base_dir!r}
_ALLOWED_FONT_FILES = {allowed_files}
for _font_file in _ALLOWED_FONT_FILES:
    _font_path = os.path.join(_ALLOWED_FONT_DIR, _font_file)
    if os.path.exists(_font_path):
        try:
            fm.fontManager.addfont(_font_path)
        except Exception:
            pass

plt.rcParams['font.sans-serif'] = {allowed_families}
plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['axes.unicode_minus'] = False
"""