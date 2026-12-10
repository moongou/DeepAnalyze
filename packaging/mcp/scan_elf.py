#!/usr/bin/env python3
"""开发辅助：扫描目录内全部 ELF 文件的架构、系统库依赖与符号版本要求。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from elfinfo import read_elf, standard_library_names, system_requirements  # noqa: E402


def main(argv: list[str]) -> int:
    root = Path(argv[1])
    infos = [read_elf(path) for path in sorted(root.rglob("*")) if path.is_file() and not path.is_symlink()]
    infos = [info for info in infos if info is not None]
    summary = system_requirements(infos)
    standard = standard_library_names()
    print("ELF 文件数:", len(infos))
    print("架构:", summary["machines"])
    print("最高 glibc 符号版本:", summary["glibc_max"])
    print("需要系统提供的 libstdc++/libgcc 符号版本:", summary["system_symbol_versions"])
    print("自带运行库副本:", json.dumps(summary["vendored_runtime_libraries"], ensure_ascii=False))
    print("非 glibc 基础库的依赖（需随包自带或由系统提供）:")
    for soname, count in summary["needed_sonames"].items():
        if soname not in standard:
            present = sorted(str(p.relative_to(root)) for p in root.rglob(soname + "*") if p.is_file())
            print(f"   {soname}  (被 {count} 个文件引用)  包内文件: {present[:4]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
