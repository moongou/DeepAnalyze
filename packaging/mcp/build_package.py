#!/usr/bin/env python3
"""构建 DeepAnalyze MCP 离线安装包：自解压 ``.run`` 与等价的 ``.tar.gz``。

在联网的构建机上运行（需要 uv；重建管理页时还需要 Node）：

    .venv-mcp/bin/python packaging/mcp/build_package.py

产物位于 ``exports/mcp/dist/``：每个版本目录自包含独立解释器、全部依赖、应用代码、
MCP 服务与管理页静态文件；不含模型权重、账号数据、密钥与 node_modules。
``--platform macos-arm64`` 只用于在本机演练安装/升级/回滚流程，不用于交付。
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from elfinfo import read_elf, system_requirements  # noqa: E402
from mcp_service import app_version, package_version  # noqa: E402
from stage import stage_release  # noqa: E402

PYTHON_VERSION = "3.12.13"
# 归档内统一使用固定的时间戳与 root 属主，相同输入重复构建得到的 tar.gz 一致。
ARCHIVE_EPOCH = 1767225600
DEFAULT_INDEX = "https://mirrors.aliyun.com/pypi/simple/"
TEMPLATE_FILES = ("install.sh", "install_helper.py", "deepanalyze-mcp.sh", "deepanalyze-mcp.service")
SITE_MARKER = ".deepanalyze-mcp-site.json"

# 依赖树中不随包分发的包（名称为 dist-info 中的规范名）及其原因。
EXCLUDED_RUNTIME_PACKAGES = {
    "nvidia-nccl-cu12": "xgboost 在 Linux 上声明依赖的 CUDA 通信库（约 430 MB）。目标机为纯 CPU；"
                        "现有 Docker 镜像同样以 --no-deps 安装 xgboost，不包含该库。",
}
# wheels 没有自带、而系统不一定预装的运行库：从依赖树里其他 wheel 自带的副本中提取，
# 放入 runtime/lib/compat 并由启动脚本加入 LD_LIBRARY_PATH。
COMPAT_LIBRARIES = {
    "libgomp.so.1": ("xgboost.libs", "libgomp-*.so.1.0.0", "libgomp.so.1.0.0"),
}
LIBGOMP_NOTICE = """libgomp（GNU OpenMP 运行库）
来源：PyPI 上 xgboost wheel（manylinux aarch64）随包自带的 libgomp 副本。
许可：GPL-3.0-or-later，适用 GCC Runtime Library Exception 3.1 —— 允许作为运行库随
独立作品分发。lightgbm 与 numba 的扩展模块在加载时需要它，而各自的 wheel 没有自带，
目标系统也不保证预装，因此在此单独提供一份。
"""
RUNTIME_TRIM_DIRS = (
    "share/man", "share/terminfo", "include", "lib/python3.12/test", "lib/python3.12/idlelib",
    "lib/python3.12/turtledemo", "lib/python3.12/config-3.12-aarch64-linux-gnu", "lib/python3.12/config-3.12-darwin",
)
# 解释器目录内不应出现的解释器脚本（保留 pip）。
RUNTIME_TRIM_BIN_PREFIXES = ("2to3", "idle", "pydoc")

PLATFORMS = {
    "linux-aarch64": {
        "label": "linux-aarch64",
        "python_spec": f"cpython-{PYTHON_VERSION}-linux-aarch64-gnu",
        "requirements": "requirements/linux-aarch64-cp312.txt",
        "uv_platform_args": ["--python-platform", "aarch64-manylinux_2_28", "--python-version", "3.12"],
        "elf_expected": "aarch64",
        "glibc_max_allowed": "2.28",
    },
    "macos-arm64": {
        "label": "macos-arm64",
        "python_spec": f"cpython-{PYTHON_VERSION}-macos-aarch64-none",
        "requirements": "requirements/macos-arm64-cp312.txt",
        # 锁文件按 CPython 3.12 解析；不指定版本时 uv 会选中目录里现有的其他解释器。
        "uv_platform_args": ["--python-version", "3.12"],
        "elf_expected": None,
        "glibc_max_allowed": None,
    },
}


class BuildError(RuntimeError):
    pass


def log(message: str) -> None:
    print(f"==> {message}", flush=True)


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    display = " ".join(command)
    log(f"运行：{display}")
    subprocess.run(command, cwd=str(cwd) if cwd else None, env=env, check=True)


def normalize_name(dist_info: str) -> str:
    return dist_info[:-len(".dist-info")].split("-")[0].replace("_", "-").lower()


def drop_excluded_packages(site: Path, reasons: dict[str, str]) -> list[str]:
    """Remove excluded distributions file by file (per their RECORD), then prune empty directories."""
    removed = []
    for dist_info in sorted(site.glob("*.dist-info")):
        reason = reasons.get(normalize_name(dist_info.name))
        if not reason:
            continue
        record = dist_info / "RECORD"
        listed = []
        if record.is_file():
            listed = [line.split(",")[0] for line in record.read_text(encoding="utf-8").splitlines() if line]
        for relative in listed:
            candidate = Path(relative)
            if not candidate.is_absolute() and ".." not in candidate.parts and (site / candidate).exists():
                (site / candidate).unlink()
        if dist_info.exists():
            shutil.rmtree(dist_info)
        removed.append(f"{dist_info.name}：{reason}")
    for directory in sorted((p for p in site.rglob("*") if p.is_dir() and not p.is_symlink()), key=lambda p: len(p.parts), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    return removed


def prepare_site(cache: Path, platform: dict, index_url: str, reuse: bool) -> Path:
    site = cache / f"site-{platform['label']}"
    lock = HERE / platform["requirements"]
    stamp = json.dumps({"lock": sha256_of(lock), "excluded": sorted(EXCLUDED_RUNTIME_PACKAGES)}, ensure_ascii=False)
    marker = site / SITE_MARKER
    # 缓存可复用的前提：依赖锁与本脚本的排除规则都没有变化。
    reusable = reuse and marker.is_file() and marker.read_text(encoding="utf-8") == stamp
    if reusable:
        log(f"复用已安装的依赖树：{site}")
    else:
        if site.exists():
            shutil.rmtree(site)
        environment = dict(os.environ, UV_DEFAULT_INDEX=index_url)
        run([
            "uv", "pip", "install", "--target", str(site), "--require-hashes", "-r", str(lock),
            *platform["uv_platform_args"],
        ], env=environment)
        # 控制台脚本与锁文件不随包分发。
        shutil.rmtree(site / "bin", ignore_errors=True)
        for junk in site.glob(".lock"):
            junk.unlink()
        for item in drop_excluded_packages(site, EXCLUDED_RUNTIME_PACKAGES if platform["elf_expected"] else {}):
            log(f"已排除 {item}")
        # 本地构建的包会记录构建机路径；元数据不需要它。
        for direct in site.glob("*.dist-info/direct_url.json"):
            if "file://" in direct.read_text(encoding="utf-8"):
                direct.unlink()
        for cache_dir in site.rglob("__pycache__"):
            shutil.rmtree(cache_dir, ignore_errors=True)
        marker.write_text(stamp, encoding="utf-8")
    return site


def prepare_runtime(cache: Path, platform: dict) -> Path:
    install_dir = cache / f"python-{platform['label']}"
    environment = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(install_dir))
    expected = install_dir / platform["python_spec"]
    if not (expected / "bin" / f"python{PYTHON_VERSION[:4]}").exists():
        run(["uv", "python", "install", platform["python_spec"]], env=environment)
    return expected


def copy_runtime(runtime_source: Path, target: Path, site: Path, platform: dict) -> None:
    shutil.copytree(runtime_source, target, symlinks=True)
    for relative in RUNTIME_TRIM_DIRS:
        shutil.rmtree(target / relative, ignore_errors=True)
    for script in (target / "bin").iterdir():
        if script.name.startswith(RUNTIME_TRIM_BIN_PREFIXES):
            script.unlink()
    site_packages = target / "lib" / f"python{PYTHON_VERSION[:4]}" / "site-packages"
    shutil.copytree(site, site_packages, dirs_exist_ok=True, symlinks=True)
    for cache_dir in target.rglob("__pycache__"):
        shutil.rmtree(cache_dir, ignore_errors=True)

    if platform["elf_expected"]:
        compat = target / "lib" / "compat"
        compat.mkdir(parents=True, exist_ok=True)
        copied = []
        for soname, (library_dir, pattern, extra_name) in COMPAT_LIBRARIES.items():
            matches = sorted((site_packages / library_dir).glob(pattern))
            if not matches:
                raise BuildError(f"依赖树中找不到 {library_dir}/{pattern}，无法提供 {soname}")
            shutil.copy2(matches[0], compat / soname)
            shutil.copy2(matches[0], compat / extra_name)
            copied.append(soname)
        (compat / "NOTICE.txt").write_text(LIBGOMP_NOTICE, encoding="utf-8")
        log(f"已随包提供系统运行库兼容副本：{', '.join(copied)}")


def write_templates(package_dir: Path) -> None:
    for name in TEMPLATE_FILES:
        shutil.copy2(HERE / "templates" / name, package_dir / name)


def file_list(package_dir: Path) -> list[Path]:
    return sorted(p for p in package_dir.rglob("*") if p.is_file() and not p.is_symlink() and p.name not in ("manifest.json", "SHA256SUMS"))


def sha256_of(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def elf_summary(release: Path, platform: dict) -> dict:
    """Binary facts recorded in the manifest; fails the build when a binary is not meant for the target."""
    if not platform["elf_expected"]:
        return {}
    infos = [info for info in (read_elf(path) for path in sorted(release.rglob("*")) if path.is_file() and not path.is_symlink()) if info]
    summary = system_requirements(infos)
    if set(summary["machines"]) != {platform["elf_expected"]}:
        raise BuildError(f"安装包内存在非 {platform['elf_expected']} 的二进制：{summary['machines']}")
    allowed = platform["glibc_max_allowed"]
    if allowed and tuple(int(part) for part in summary["glibc_max"].split(".")) > tuple(int(part) for part in allowed.split(".")):
        raise BuildError(f"安装包内的二进制要求 glibc {summary['glibc_max']}，高于目标上限 {allowed}")
    return summary


def write_package_env(package_dir: Path, platform: dict, total_bytes: int) -> None:
    """package.env 供安装脚本在解释器可用之前读取（版本、架构、glibc 下限、磁盘空间需求）。"""
    values = {
        "PACKAGE_VERSION": package_version(),
        "PACKAGE_PLATFORM": platform["label"],
        "PACKAGE_GLIBC_MIN": platform["glibc_max_allowed"] or "0",
        "PACKAGE_PYTHON": f"runtime/bin/python{PYTHON_VERSION[:4]}",
        "PACKAGE_SIZE_BYTES": total_bytes,
    }
    (package_dir / "package.env").write_text("".join(f"{key}='{value}'\n" for key, value in values.items()), encoding="utf-8")


def write_manifest(package_dir: Path, platform: dict, binaries: dict, digests: dict[str, str], total_bytes: int) -> dict:
    manifest = {
        "schema": 1,
        "package": "deepanalyze-mcp",
        "version": package_version(),
        "app_version": app_version(),
        "platform": platform["label"],
        "python": PYTHON_VERSION,
        "glibc_min": platform["glibc_max_allowed"] or "",
        "file_count": len(digests),
        "size_bytes": total_bytes,
        "elf": binaries,
    }
    (package_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (package_dir / "SHA256SUMS").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in sorted(digests.items())), encoding="utf-8",
    )
    return manifest


def build_tarball(package_dir: Path, tar_path: Path) -> None:
    root_name = package_dir.name
    with open(tar_path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=ARCHIVE_EPOCH) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.GNU_FORMAT) as archive:
                entries = sorted(package_dir.rglob("*"), key=lambda p: p.relative_to(package_dir).as_posix())
                for path in [package_dir, *entries]:
                    relative = path.relative_to(package_dir).as_posix()
                    name = root_name if relative == "." else f"{root_name}/{relative}"
                    info = tarfile.TarInfo(name)
                    info.uid = info.gid = 0
                    info.uname = info.gname = "root"
                    info.mtime = ARCHIVE_EPOCH
                    if path.is_symlink():
                        info.type = tarfile.SYMTYPE
                        info.linkname = os.readlink(path)
                        info.mode = 0o777
                        archive.addfile(info)
                    elif path.is_dir():
                        info.type = tarfile.DIRTYPE
                        info.mode = 0o755
                        archive.addfile(info)
                    elif path.is_file():
                        info.type = tarfile.REGTYPE
                        info.size = path.stat().st_size
                        info.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                        with open(path, "rb") as handle:
                            archive.addfile(info, handle)


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 22), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def build_run(tar_path: Path, run_path: Path, platform: dict) -> None:
    header = (HERE / "templates" / "run-header.sh").read_text(encoding="utf-8")
    payload_sha = sha256_file(tar_path)
    replacements = {
        "@PACKAGE_VERSION@": package_version(),
        "@PACKAGE_PLATFORM@": platform["label"],
        "@PACKAGE_BUILT@": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "@PAYLOAD_SHA256@": payload_sha,
        "@PAYLOAD_BYTES@": str(tar_path.stat().st_size),
    }
    for key, value in replacements.items():
        header = header.replace(key, value)
    marker = "__DEEPANALYZE_MCP_PAYLOAD_BELOW__"
    if header.count(marker) != 1:
        raise BuildError("自解压头部的数据起始标记数量异常")
    with open(run_path, "wb") as out:
        out.write(header.rstrip("\n").encode("utf-8") + b"\n" + marker.encode("ascii") + b"\n")
        with open(tar_path, "rb") as payload:
            shutil.copyfileobj(payload, out, 1 << 22)
    os.chmod(run_path, 0o755)


def build_web(skip: bool) -> None:
    web = ROOT / "mcp_service" / "web"
    if skip and (web / "dist" / "index.html").is_file():
        log("沿用已有的管理页构建（mcp_service/web/dist）")
        return
    if not (web / "node_modules").is_dir():
        run(["npm", "install", "--registry=https://registry.npmmirror.com", "--no-audit", "--no-fund"], cwd=web)
    run(["npm", "run", "build"], cwd=web)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 DeepAnalyze MCP 离线安装包")
    parser.add_argument("--platform", choices=sorted(PLATFORMS), default="linux-aarch64")
    parser.add_argument("--output", default=str(ROOT / "exports" / "mcp" / "dist"), help="产物目录")
    parser.add_argument("--cache", default=str(ROOT / "exports" / "mcp" / "build-cache"), help="解释器与依赖缓存目录")
    parser.add_argument("--index-url", default=DEFAULT_INDEX, help="PyPI 镜像")
    parser.add_argument("--reuse-site", action="store_true", help="复用缓存中已安装的依赖树（依赖锁未变化时可用）")
    parser.add_argument("--skip-web", action="store_true", help="不重新构建管理页，沿用 mcp_service/web/dist")
    parser.add_argument("--skip-verify", action="store_true", help="构建后不自动运行包体检")
    args = parser.parse_args(argv)

    if not shutil.which("uv"):
        print("错误：构建需要 uv（https://docs.astral.sh/uv/）", file=sys.stderr)
        return 1
    platform = PLATFORMS[args.platform]
    cache = Path(args.cache).resolve()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    log(f"构建 deepanalyze-mcp {package_version()}（应用版本 {app_version()}，平台 {platform['label']}）")

    build_web(args.skip_web)

    package_name = f"deepanalyze-mcp-{package_version()}-{platform['label']}"
    work = cache / "work" / package_name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    release = work / "release"
    log(f"放置应用代码与管理页：{release}")
    if not stage_release(ROOT, release, mode="copy", web_source=ROOT / "mcp_service" / "web" / "dist")["web"]:
        raise BuildError("管理页尚未构建：mcp_service/web/dist 缺少 index.html")

    site = prepare_site(cache, platform, args.index_url, args.reuse_site)
    runtime_source = prepare_runtime(cache, platform)
    log(f"组装独立解释器与依赖：{runtime_source}")
    copy_runtime(runtime_source, release / "runtime", site, platform)

    write_templates(work)
    binaries = elf_summary(release, platform)
    # package.env 必须先于摘要生成写出，才能被纳入 SHA256SUMS。
    total_bytes = sum(path.stat().st_size for path in file_list(work))
    write_package_env(work, platform, total_bytes)
    log("计算文件摘要并生成清单")
    digests = {path.relative_to(work).as_posix(): sha256_of(path) for path in file_list(work)}
    manifest = write_manifest(work, platform, binaries, digests, total_bytes)

    tar_path = output / f"{package_name}.tar.gz"
    log(f"打包：{tar_path.name}")
    build_tarball(work, tar_path)
    run_path = output / f"{package_name}.run"
    build_run(tar_path, run_path, platform)
    for artifact in (tar_path, run_path):
        digest = sha256_file(artifact)
        (artifact.parent / f"{artifact.name}.sha256").write_text(f"{digest}  {artifact.name}\n", encoding="utf-8")
        log(f"产物：{artifact.name}（{artifact.stat().st_size / 1048576:.1f} MB，sha256 {digest[:16]}…）")
    log(f"未压缩 {total_bytes / 1048576:.0f} MB，{manifest['file_count']} 个文件；用时 {time.monotonic() - started:.0f} 秒")
    shutil.rmtree(work, ignore_errors=True)

    if not args.skip_verify:
        log("运行包体检")
        from verify_package import verify
        report = verify(tar_path)
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
        if report["ok"]:
            for note in report.get("notes", []):
                print(f"    说明：{note}")
        else:
            print("包体检未通过：", file=sys.stderr)
            for problem in report["problems"]:
                print(f"  - {problem}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
