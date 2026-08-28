"""Administrator CLI for resumable local imports and offline knowledge transfer."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
from typing import Iterator, Optional, Sequence

from .store import KnowledgeStore


IMPORT_STATUSES = ("imported", "updated", "unchanged", "failed", "needs_conversion")


def _emit(value: dict) -> None:
    print(json.dumps(value, ensure_ascii=False), flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DeepAnalyze 离线业务知识库（仅本机管理员目录导入）")
    parser.add_argument("--root", required=True, type=Path, help="账户专用知识目录，包含 knowledge.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    importing = commands.add_parser("import", help="逐文件导入文件或目录，重复执行自动增量跳过")
    importing.add_argument("path", type=Path)
    importing.add_argument("--namespace", default="default")
    commands.add_parser("stats", help="显示统计；空库不会被创建")
    searching = commands.add_parser("search", help="离线检索表、字段、代码与业务规范")
    searching.add_argument("query")
    searching.add_argument("--limit", type=int, default=10)
    searching.add_argument("--namespace")
    commands.add_parser("backup", help="导出提取知识与出处，不包含原始文件或账户凭据").add_argument("output", type=Path)
    commands.add_parser("restore", help="还原备份：完全一致来源覆盖，不同版本追加").add_argument("source", type=Path)
    return parser


def _paths(path: Path, prefix: Path, excluded: Path) -> Iterator[tuple]:
    if path.is_symlink() or path.resolve() == excluded:
        return
    if path.is_file():
        yield path, path.relative_to(prefix).as_posix()
        return
    try:
        with os.scandir(path) as entries:
            children = tuple(sorted(entries, key=lambda entry: entry.name))
    except OSError:
        yield path, path.relative_to(prefix).as_posix()
        return
    for child in children:
        if child.is_symlink():
            continue
        child_path = Path(child.path)
        if child.is_dir(follow_symlinks=False):
            yield from _paths(child_path, prefix, excluded)
        elif child.is_file(follow_symlinks=False):
            yield child_path, child_path.relative_to(prefix).as_posix()


def _batch_import(store: KnowledgeStore, path: Path, namespace: str) -> int:
    if path.is_symlink() or not path.exists():
        raise ValueError("导入路径不存在或是符号链接，请选择本机普通文件或目录。")
    if not path.is_file() and not path.is_dir():
        raise ValueError("导入对象必须是普通文件或目录。")
    excluded = Path(store.root).resolve()
    if path.resolve() == excluded or excluded in path.resolve().parents:
        raise ValueError("不能把知识库存储目录本身作为资料目录导入。")
    summary = {status: 0 for status in IMPORT_STATUSES}
    prefix = path if path.is_dir() else path.parent
    for filename, relative_path in _paths(path, prefix, excluded):
        try:
            result = store.ingest_file(filename, source_path=relative_path, namespace=namespace)
        except (OSError, ValueError, sqlite3.Error):
            result = {"source_path": relative_path, "namespace": namespace, "status": "failed",
                      "document_id": None, "entry_count": 0, "warnings": [],
                      "error": "导入失败，请检查路径、文件格式和知识库写入权限。"}
        _emit(result)
        status = result["status"]
        summary = {**summary, status: summary[status] + 1}
    _emit({"summary": {"total": sum(summary.values()), **summary}})
    return 1 if summary["failed"] or summary["needs_conversion"] else 0


def main(arguments: Optional[Sequence[str]] = None) -> int:
    args = _parser().parse_args(arguments)
    store = KnowledgeStore(args.root)
    try:
        if args.command == "import":
            return _batch_import(store, args.path, args.namespace)
        if args.command == "stats":
            _emit(store.stats())
        elif args.command == "search":
            _emit({"results": store.search(args.query, args.limit, args.namespace)})
        elif args.command == "backup":
            _emit({"backup": str(store.backup(args.output))})
        elif args.command == "restore":
            _emit({"restore": store.restore(args.source)})
        return 0
    except (OSError, ValueError, sqlite3.Error) as error:
        message = str(error) if isinstance(error, ValueError) else "知识库操作失败，请检查目标是否存在、文件格式和读写权限。"
        _emit({"error": message})
        return 1
