#!/usr/bin/env python3
"""从已构建的安装包制作演练用变体（仅供安装/升级/回滚流程测试，不用于交付）。

    python packaging/mcp/make_test_variant.py --from <包.tar.gz> --out <目录> --revision 2 [--break-startup]

把 tar.gz 解开成 install.sh 所在的目录，按给定修订号改写版本号（或注入一个让服务
无法启动的错误），然后重新生成清单与校验和，得到一个可以直接 ``bash install.sh`` 的目录。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from build_package import PLATFORMS, file_list, sha256_of, write_manifest, write_package_env  # noqa: E402
from mcp_service import app_version  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="制作安装流程演练用的安装包变体")
    parser.add_argument("--from", dest="source", required=True, help="已构建的 tar.gz")
    parser.add_argument("--out", required=True, help="输出目录（必须不存在）")
    parser.add_argument("--revision", type=int, required=True, help="新的 MCP 包修订号")
    parser.add_argument("--break-startup", action="store_true", help="注入一个让服务启动即退出的错误")
    args = parser.parse_args(argv)

    source, out = Path(args.source).resolve(), Path(args.out).resolve()
    if out.exists():
        print(f"错误：输出目录已存在：{out}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(out.parent), prefix=".variant-") as tmp:
        with tarfile.open(source, "r:gz") as archive:
            archive.extractall(tmp, filter="data")
        extracted = Path(tmp) / source.name[: -len(".tar.gz")]
        shutil.move(str(extracted), str(out))

    platform = PLATFORMS["linux-aarch64"]
    old_version = json.loads((out / "manifest.json").read_text(encoding="utf-8"))["version"]
    new_version = f"{app_version()}+mcp.{args.revision}"
    init = out / "release" / "mcp_service" / "__init__.py"
    text, count = re.subn(r"^MCP_REVISION = \d+", f"MCP_REVISION = {args.revision}", init.read_text(encoding="utf-8"), flags=re.M)
    if count != 1:
        print("错误：找不到 MCP_REVISION 定义", file=sys.stderr)
        return 1
    init.write_text(text, encoding="utf-8")
    if args.break_startup:
        entry = out / "release" / "mcp_service" / "__main__.py"
        entry.write_text(
            "raise SystemExit('演练用变体：故意无法启动')\n" + entry.read_text(encoding="utf-8"), encoding="utf-8",
        )
    renamed = out.with_name(out.name.replace(old_version, new_version))
    out.rename(renamed)
    out = renamed

    # 重写清单与校验和；版本号取变体的值（构建机上的修订号仍是原值）。
    old_manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    binaries = old_manifest["elf"]
    (out / "manifest.json").unlink()
    (out / "SHA256SUMS").unlink()
    total_bytes = sum(path.stat().st_size for path in file_list(out))
    write_package_env(out, platform, total_bytes)
    env_path = out / "package.env"
    env_path.write_text(
        re.sub(r"^PACKAGE_VERSION='.*'$", f"PACKAGE_VERSION='{new_version}'", env_path.read_text(encoding="utf-8"), flags=re.M),
        encoding="utf-8",
    )
    digests = {path.relative_to(out).as_posix(): sha256_of(path) for path in file_list(out)}
    manifest = write_manifest(out, platform, binaries, digests, total_bytes)
    manifest["version"] = new_version
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"变体目录：{out}（版本 {old_version} -> {new_version}{'，故意无法启动' if args.break_startup else ''}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
