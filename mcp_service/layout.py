"""代码目录与数据目录之间的链接约定。

应用把 configs、workspace、deepanalyze.db 等数据位置写死在代码目录下
（``backend.py`` 模块级常量），其安全检查只拒绝账户级或会话级的符号链接。
安装器因此在每个版本目录内建立指向数据目录的根级链接：升级只更换版本目录，
数据不搬家，应用代码无需改动。
"""
from __future__ import annotations

import os
from pathlib import Path

# 版本目录内的相对位置 -> 数据目录内的相对位置。
DATA_LINKS: dict[str, str] = {
    "demo/chat/configs": "configs",
    "demo/chat/workspace": "workspace",
    "demo/chat/projects": "projects",
    "demo/chat/deepanalyze.db": "deepanalyze.db",
    "demo/chat/yutu_backups": "yutu_backups",
    "demo/chat/yutu_zhanyilu.html": "yutu_zhanyilu.html",
    "demo/chat/logs": "logs",
    "demo/chat/temp": "temp",
    # 技能市场的安装状态写在 <repo>/workspace/_skill_installs.json，与账户工作区不是同一目录。
    "workspace": "skill_workspace",
}
MARKER_NAME = ".deepanalyze-mcp-data"


class LayoutError(RuntimeError):
    """代码目录与数据目录的链接无法建立或与预期不符。"""


def mark_data_dir(data_dir: Path) -> None:
    """Stamp the data directory so a later start can tell it from an unrelated directory."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    marker = data_dir / MARKER_NAME
    if not marker.exists():
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write("deepanalyze-mcp data directory\n")


def _same_target(link: Path, target: Path) -> bool:
    """Whether a link resolves to ``target``; relative links (with ``..`` segments) are resolved first."""
    try:
        current = os.readlink(link)
    except OSError:
        return False
    if not os.path.isabs(current):
        current = os.path.join(os.path.dirname(str(link)), current)
    return os.path.realpath(current) == os.path.realpath(str(target))


def link_problems(app_root: Path, data_dir: Path) -> list[str]:
    """Describe every data link that is missing or points outside the data directory."""
    app_root, data_dir = Path(app_root), Path(data_dir).resolve()
    problems = []
    for relative, name in DATA_LINKS.items():
        link, target = app_root / relative, data_dir / name
        if link.is_symlink():
            if not _same_target(link, target):
                problems.append(f"{relative} 指向 {os.readlink(link)}，而不是数据目录中的 {name}。")
        elif link.exists():
            problems.append(f"{relative} 是代码目录内的真实{'目录' if link.is_dir() else '文件'}，未链接到数据目录。")
        else:
            problems.append(f"{relative} 缺失。")
    return problems


def ensure_data_links(app_root: Path, data_dir: Path, *, relink: bool = False, relative: bool = False) -> list[str]:
    """Create the data links inside a version directory; returns the created or updated links.

    Existing real directories are only replaced when empty (a freshly unpacked release);
    a non-empty one means data is living in the code directory and is left untouched.
    A link that points elsewhere is re-pointed only with ``relink``. With ``relative``
    the links are written relative to their own directory, so an installation whose
    data directory sits inside the installation root can be moved as a whole.
    """
    app_root, data_dir = Path(app_root), Path(data_dir).resolve()
    for name in DATA_LINKS.values():
        (data_dir / name).parent.mkdir(parents=True, exist_ok=True)
        if name not in ("deepanalyze.db", "yutu_zhanyilu.html"):
            (data_dir / name).mkdir(parents=True, exist_ok=True)

    changed = []
    for relative_path, name in DATA_LINKS.items():
        link, target = app_root / relative_path, data_dir / name
        if link.is_symlink():
            if _same_target(link, target):
                continue
            if not relink:
                raise LayoutError(f"{link} 已指向 {os.readlink(link)}；如需改用新的数据目录请使用重新链接选项。")
            link.unlink()
        elif link.exists():
            if not link.is_dir() or any(link.iterdir()):
                raise LayoutError(f"{link} 是代码目录内的非空真实路径；安装包不应携带数据，请先确认其中的内容。")
            link.rmdir()
        link.parent.mkdir(parents=True, exist_ok=True)
        destination = os.path.relpath(target, link.parent) if relative else str(target)
        link.symlink_to(destination, target_is_directory=target.is_dir())
        changed.append(relative_path)
    return changed


def remove_data_links(app_root: Path) -> list[str]:
    """Remove the data links of a version directory without touching their targets."""
    removed = []
    for relative in DATA_LINKS:
        link = Path(app_root) / relative
        if link.is_symlink():
            link.unlink()
            removed.append(relative)
    return removed
