#!/usr/bin/env python3
"""Place the code in the layout of an installed release.

The build copies (``--mode copy``) into the package payload; local development
links to the checkout (``--mode symlink``) so edits are live. Either way the result
is the directory tree the installer creates, with the data links of
``mcp_service.layout`` pointing at the chosen data directory.
"""
from __future__ import annotations

import argparse
import fnmatch
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from mcp_service.layout import DATA_LINKS, ensure_data_links, mark_data_dir  # noqa: E402

# 代码目录内不应出现在发布目录里的内容：前端、数据、缓存、测试与开发脚本。
APP_TOP_LEVEL_EXCLUDED_DIRS = {
    "frontend", "configs", "workspace", "projects", "logs", "yutu_backups", "state", "temp",
    "fixtures", "scripts", "__pycache__", ".pytest_cache", ".runtime_bin", "node_modules", ".next",
}
APP_TOP_LEVEL_EXCLUDED_FILES = (
    "deepanalyze.db*", "yutu_zhanyilu.html", "test_*.py", "requirements*.txt",
    "start.sh", "stop.sh", "start.bat", "stop.bat", "*.md", ".DS_Store",
)
SERVICE_TOP_LEVEL_EXCLUDED_DIRS = {"web", "tests", "__pycache__", ".pytest_cache", ".venv", "node_modules"}
# 本机开发脚本与说明文件不随包分发。
SERVICE_TOP_LEVEL_EXCLUDED_FILES = ("*.md", ".DS_Store", "dev.sh")
# API/workspace 是独立 API 服务在本机留下的运行数据（被 git 忽略：账户库、审计库、生成的报告、技能目录缓存）。
# 分析链不读取它：backend.py 只为网页版“技能市场”的列表读其中的技能目录文件，没有时按空列表处理。
API_TOP_LEVEL_EXCLUDED_DIRS = {"tests", "__pycache__", ".pytest_cache", "workspace"}
# 缓存与系统噪音在任何层级都排除。
EVERYWHERE_EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".DS_Store"}
EVERYWHERE_EXCLUDED_FILES = ("*.pyc", "*.pyo", ".DS_Store")
TOP_LEVEL_EXCLUDED_FILES = ("*.md", ".DS_Store")


def _excluded(name: str, dirs: set[str] | frozenset[str], files: tuple[str, ...]) -> bool:
    return name in dirs or any(fnmatch.fnmatch(name, pattern) for pattern in files)


def _copy_tree(source: Path, target: Path, *, top_dirs: frozenset[str] = frozenset(), top_files: tuple[str, ...] = ()) -> None:
    """Copy a package tree, applying the top-level rules once and cache rules everywhere."""
    target.mkdir(parents=True, exist_ok=True)
    for entry in sorted(source.iterdir()):
        if entry.name.startswith(".") or _excluded(entry.name, top_dirs, top_files):
            continue
        if entry.is_dir():
            if entry.name not in EVERYWHERE_EXCLUDED_DIRS:
                _copy_tree(entry, target / entry.name)
        elif not any(fnmatch.fnmatch(entry.name, pattern) for pattern in EVERYWHERE_EXCLUDED_FILES):
            shutil.copy2(entry, target / entry.name)


def _replace(source: Path, target: Path) -> None:
    if target.is_symlink():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    elif target.exists():
        target.unlink()
    if source.is_dir():
        target.symlink_to(source.resolve(), target_is_directory=True)
    else:
        shutil.copy2(source, target)


def _stage_copy(source_root: Path, dest: Path) -> None:
    _copy_tree(source_root / "demo" / "chat", dest / "demo" / "chat",
               top_dirs=frozenset(APP_TOP_LEVEL_EXCLUDED_DIRS), top_files=APP_TOP_LEVEL_EXCLUDED_FILES)
    _copy_tree(source_root / "mcp_service", dest / "mcp_service",
               top_dirs=frozenset(SERVICE_TOP_LEVEL_EXCLUDED_DIRS), top_files=SERVICE_TOP_LEVEL_EXCLUDED_FILES)
    _copy_tree(source_root / "API", dest / "API",
               top_dirs=frozenset(API_TOP_LEVEL_EXCLUDED_DIRS), top_files=TOP_LEVEL_EXCLUDED_FILES)
    shutil.copy2(source_root / "VERSION", dest / "VERSION")
    fonts = dest / "assets" / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    for font in sorted((source_root / "assets" / "fonts").glob("*.ttf")):
        shutil.copy2(font, fonts / font.name)
    shutil.copy2(source_root / "assets" / "report_cover_logo.jpg", dest / "assets" / "report_cover_logo.jpg")


def _stage_symlink(source_root: Path, dest: Path) -> None:
    app_target = dest / "demo" / "chat"
    app_target.mkdir(parents=True, exist_ok=True)
    for entry in sorted((source_root / "demo" / "chat").iterdir()):
        excluded = (
            entry.name.startswith(".")
            or _excluded(entry.name, frozenset(APP_TOP_LEVEL_EXCLUDED_DIRS), APP_TOP_LEVEL_EXCLUDED_FILES)
        )
        if not excluded and f"demo/chat/{entry.name}" not in DATA_LINKS:
            _replace(entry, app_target / entry.name)
    for name in ("mcp_service", "API", "assets", "VERSION"):
        _replace(source_root / name, dest / name)


def place_web(dest: Path, source: Path, *, link: bool) -> bool:
    """Publish the static management page as ``<release>/web``; False when it is not built."""
    if not (source / "index.html").is_file():
        return False
    target = dest / "web"
    if link:
        _replace(source, target)
    else:
        if target.is_symlink():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        shutil.copytree(source, target)
    return True


def stage_release(source_root: Path, dest: Path, *, mode: str, data_dir: Path | None = None,
                  web_source: Path | None = None) -> dict[str, object]:
    """Create or refresh a release tree and (when given) link it to the data directory."""
    if mode not in ("copy", "symlink"):
        raise ValueError(f"未知的放置方式：{mode}")
    source_root, dest = Path(source_root).resolve(), Path(dest).resolve()
    if mode == "copy":
        if dest.exists() and any(dest.iterdir()):
            raise ValueError(f"目标目录非空：{dest}")
        _stage_copy(source_root, dest)
    else:
        _stage_symlink(source_root, dest)
    web = place_web(dest, Path(web_source or source_root / "mcp_service" / "web" / "dist"), link=mode == "symlink")
    linked: list[str] = []
    if data_dir is not None:
        data_dir = Path(data_dir).resolve()
        mark_data_dir(data_dir)
        linked = ensure_data_links(dest, data_dir, relink=True)
    return {
        "dest": str(dest), "mode": mode, "web": web,
        "data_dir": None if data_dir is None else str(data_dir), "links": linked,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按安装后的目录形态放置代码。")
    parser.add_argument("--dest", required=True, help="发布目录")
    parser.add_argument("--data-dir", help="数据目录；给出时建立代码目录到数据目录的链接")
    parser.add_argument("--mode", choices=("copy", "symlink"), default="copy")
    parser.add_argument("--source", default=str(ROOT), help="源码根目录")
    parser.add_argument("--web", help="管理页静态构建目录，缺省为 mcp_service/web/dist")
    args = parser.parse_args(argv)
    try:
        result = stage_release(Path(args.source), Path(args.dest), mode=args.mode,
                               data_dir=Path(args.data_dir) if args.data_dir else None,
                               web_source=Path(args.web) if args.web else None)
    except (ValueError, OSError) as error:
        print(f"放置失败：{error}", file=sys.stderr)
        return 1
    for key, value in result.items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
