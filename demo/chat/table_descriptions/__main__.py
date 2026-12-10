"""命令行：``python -m table_descriptions --root <账户配置目录> <命令>``。

批量上传资料、整理、查看、导出与导入，与页面共用同一套存储和整理逻辑。
整理需要解析模型：用 ``--llm-config`` 指定 JSON 文件（baseUrl / model / apiKey），否则读
``DEEPANALYZE_DEFAULT_MODEL_*`` 环境变量。
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable

from .api import MAX_FILES_PER_BATCH
from .service import OrganizeBusy, OrganizeService
from .store import DescriptionStore

OWNER = "cli"


def _model_config(path: str | None) -> dict[str, Any]:
    if path:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("模型配置必须是 JSON 对象。")
        return config
    return {
        "baseUrl": os.getenv("DEEPANALYZE_DEFAULT_MODEL_BASE_URL", "http://localhost:8000/v1"),
        "model": os.getenv("DEEPANALYZE_DEFAULT_MODEL_NAME", "DeepAnalyze-8B"),
        "apiKey": os.getenv("DEEPANALYZE_DEFAULT_MODEL_API_KEY", ""),
    }


def _generator(config: dict[str, Any], timeout: float = 120.0) -> Callable[[str, str, str], str]:
    import openai

    client = openai.OpenAI(
        base_url=str(config.get("baseUrl") or config.get("base_url") or "http://localhost:8000/v1"),
        api_key=str(config.get("apiKey") or config.get("api_key") or "dummy"),
    )

    def generate(_owner: str, system: str, prompt: str) -> str:
        response = client.with_options(max_retries=0, timeout=timeout).chat.completions.create(
            model=str(config.get("model") or "DeepAnalyze-8B"),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=0,
        )
        content = response.choices[0].message.content if response.choices else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("模型没有返回内容。")
        return content

    return generate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m table_descriptions", description="表业务描述的命令行工具")
    parser.add_argument("--root", required=True, type=Path, help="账户配置目录（configs/<账户>）")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats", help="统计")
    commands.add_parser("documents", help="列出资料")
    importing = commands.add_parser("import", help="读取并保存资料（不整理）")
    importing.add_argument("files", nargs="+", type=Path)
    organizing = commands.add_parser("organize", help="用解析模型整理资料")
    organizing.add_argument("document_ids", nargs="*", help="资料编号；不写就是全部未整理的")
    organizing.add_argument("--llm-config", help="解析模型配置的 JSON 文件；不写则读 DEEPANALYZE_DEFAULT_MODEL_*")
    listing = commands.add_parser("list", help="列出表描述")
    listing.add_argument("--query", default="")
    listing.add_argument("--status", default="", choices=("", "draft", "confirmed"))
    showing = commands.add_parser("show", help="查看一条表描述")
    showing.add_argument("table_id")
    exporting = commands.add_parser("export", help="导出为 JSON")
    exporting.add_argument("output", type=Path)
    restoring = commands.add_parser("restore", help="从导出的 JSON 导入")
    restoring.add_argument("source", type=Path)
    args = parser.parse_args(argv)

    root = args.root.resolve()
    store = DescriptionStore(root / "table_descriptions")
    try:
        if args.command == "stats":
            print(json.dumps(store.stats(), ensure_ascii=False, indent=2))
        elif args.command == "documents":
            print(json.dumps(store.documents(), ensure_ascii=False, indent=2))
        elif args.command == "import":
            failed = 0
            for path in args.files[: MAX_FILES_PER_BATCH * 50]:
                try:
                    result = store.import_document(path.name, path.read_bytes())
                except ValueError as error:
                    failed += 1
                    print(json.dumps({"filename": path.name, "ok": False, "error": str(error)}, ensure_ascii=False))
                    continue
                print(json.dumps({"filename": result["filename"], "ok": True, "document_id": result["id"],
                                  "duplicate": result["duplicate"], "chars": result["chars"]}, ensure_ascii=False))
            return 1 if failed else 0
        elif args.command == "organize":
            config = _model_config(args.llm_config)
            service = OrganizeService(lambda _owner: store, _generator(config), lambda _owner: str(config.get("model") or ""))
            ids = args.document_ids or [item["id"] for item in store.documents() if item["status"] != "organized"]
            if not ids:
                print("没有需要整理的资料。")
                return 0
            job = service.start(OWNER, ids[:MAX_FILES_PER_BATCH])
            while job["status"] in ("queued", "running"):
                time.sleep(1.0)
                job = store.job(job["id"]) or job
            print(json.dumps(job, ensure_ascii=False, indent=2))
            return 0 if job["status"] == "done" else 1
        elif args.command == "list":
            print(json.dumps(store.list_tables(args.query, args.status, 0, 200), ensure_ascii=False, indent=2))
        elif args.command == "show":
            table = store.get_table(args.table_id)
            if table is None:
                print("没有这条表描述。", file=sys.stderr)
                return 1
            print(json.dumps(table, ensure_ascii=False, indent=2))
        elif args.command == "export":
            args.output.write_text(json.dumps(store.export(), ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"已导出到 {args.output}")
        elif args.command == "restore":
            print(json.dumps(store.restore_export(json.loads(args.source.read_text(encoding="utf-8"))), ensure_ascii=False))
    except (OrganizeBusy, ValueError, OSError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
