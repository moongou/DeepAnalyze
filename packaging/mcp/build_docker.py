#!/usr/bin/env python3
"""构建 DeepAnalyze MCP 的 Docker 镜像，并导出为可离线导入的镜像包。

在联网的构建机上运行（需要 Docker；先构建 linux-aarch64 安装包，或用 --payload 指定一个已有的）：

    .venv-mcp/bin/python packaging/mcp/build_docker.py [--payload <安装包.tar.gz>] [--base <基础镜像>]

镜像里的内容与离线安装包逐字节相同：同一个安装包、同一个安装脚本，只是以 container 模式装入。
容器内的位置固定（代码 /opt/deepanalyze-mcp、数据 /data、端口 8300），宿主机的端口与数据目录
在 docker run 时用 -p、-v 指定。产物：

    exports/mcp/dist/deepanalyze-mcp-<版本>-docker-linux-arm64.tar.gz   docker load -i 导入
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

from mcp_service import package_version  # noqa: E402

DEFAULT_BASE = "rockylinux:8-minimal"
IMAGE_NAME = "deepanalyze-mcp"
# Docker 标签不允许加号：2.0.52+mcp.3 写作 2.0.52-mcp.3。
PLATFORM = "linux-aarch64"
# Docker 自己的平台写法与安装包标签不同。
DOCKER_PLATFORM = "linux/arm64"
COPY_CHUNK = 1 << 22


class BuildError(RuntimeError):
    pass


def log(message: str) -> None:
    print(f"==> {message}", flush=True)


def docker(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    command = ["docker", *args]
    return subprocess.run(command, check=check, capture_output=capture, text=True)


def image_tag(version: str) -> str:
    return f"{IMAGE_NAME}:{version.replace('+', '-')}"


def read_manifest(tar_path: Path) -> dict:
    """manifest.json 位于归档顶层目录内；它排在大部分文件之前，读到后立即停止。"""
    with tarfile.open(tar_path, "r:gz") as archive:
        for member in archive:
            if member.name.count("/") == 1 and member.name.endswith("/manifest.json"):
                stream = archive.extractfile(member)
                assert stream is not None
                return json.load(stream)
    raise BuildError(f"安装包内找不到 manifest.json：{tar_path}")


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(COPY_CHUNK), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def prepare_payload(explicit: str | None, dist: Path) -> Path:
    version = package_version()
    if explicit:
        payload = Path(explicit).resolve()
    else:
        payload = dist / f"deepanalyze-mcp-{version}-{PLATFORM}.tar.gz"
    if not payload.is_file():
        raise BuildError(f"找不到安装包：{payload}（先运行 packaging/mcp/build_package.py --platform {PLATFORM}）")
    recorded = payload.with_name(payload.name + ".sha256")
    if recorded.is_file():
        expected = recorded.read_text(encoding="utf-8").split()[0]
        log(f"核对安装包摘要：{payload.name}")
        if sha256_file(payload) != expected:
            raise BuildError("安装包与它的 .sha256 不一致：请重新构建安装包。")
    manifest = read_manifest(payload)
    if manifest.get("version") != version or manifest.get("platform") != PLATFORM:
        raise BuildError(
            f"安装包与当前源码不一致：包内是 {manifest.get('version')}（{manifest.get('platform')}），"
            f"当前源码是 {version}（{PLATFORM}）。请先重新构建安装包。"
        )
    return payload


def build(base: str, payload: Path, context: Path, tag: str) -> None:
    template = (HERE / "Dockerfile").read_text(encoding="utf-8")
    dockerfile = template.replace("@BASE@", base).replace("@VERSION@", package_version())
    shutil.rmtree(context, ignore_errors=True)
    context.mkdir(parents=True)
    (context / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    link = context / "payload.tar.gz"
    try:
        os.link(payload, link)  # 同一文件系统时不再复制一份 700 MB
    except OSError:
        shutil.copy2(payload, link)
    log(f"构建镜像 {tag}（基础镜像 {base}）")
    docker("build", "--platform", DOCKER_PLATFORM, "--provenance=false", "--sbom=false",
           "--tag", tag, "--file", str(context / "Dockerfile"), str(context))


def probe(image: str, *command: str) -> str:
    result = docker("run", "--rm", "--entrypoint", "/bin/bash", image, "-c", *command, capture=True)
    return result.stdout.strip()


# 独立 API 服务在本机留下的运行数据（API/workspace）不得进入镜像。基础镜像不带 find，用随包解释器遍历。
LOCAL_STATE_SCRIPT = r"""
import json, os
found = []
for base, dirs, files in os.walk("/opt/deepanalyze-mcp/releases"):
    if os.path.basename(base) == "workspace" and os.path.basename(os.path.dirname(base)) == "API":
        found.append(base)
        dirs[:] = []
print(json.dumps(found, ensure_ascii=False))
"""

# 在镜像内用随包解释器执行（基础镜像不带 find）：代码目录必须归 root 所有，且不允许组和其他用户写入。
OWNERSHIP_SCRIPT = r"""
import json, os, stat
problems = []
for base, dirs, files in os.walk("/opt/deepanalyze-mcp"):
    for name in dirs + files:
        path = os.path.join(base, name)
        if os.path.islink(path):
            continue
        info = os.lstat(path)
        if info.st_uid != 0:
            problems.append(f"属主不是 root：{path}")
        if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            problems.append(f"组或其他用户可写：{path}")
    if len(problems) >= 5:
        break
print(json.dumps(problems, ensure_ascii=False))
"""


def probe_python(image: str, script: str) -> str:
    result = subprocess.run(
        ["docker", "run", "--rm", "-i", "--entrypoint", "/opt/deepanalyze-mcp/current/runtime/bin/python3.12", image, "-I", "-"],
        input=script, capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def verify_image(tag: str, base: str, payload: Path) -> dict:
    """镜像体检：架构、版本、账户与权限、基础系统的软件包未被改动。"""
    log("镜像体检")
    problems: list[str] = []
    info = json.loads(docker("image", "inspect", tag, capture=True).stdout)[0]
    if info["Architecture"] != "arm64" or info["Os"] != "linux":
        problems.append(f"镜像架构是 {info['Os']}/{info['Architecture']}，应为 linux/arm64")
    version = probe(tag, "deepanalyze-mcp version")
    if version != package_version():
        problems.append(f"镜像内的版本是 {version!r}，应为 {package_version()!r}")
    manifest = read_manifest(payload)
    listing = probe(tag, "ls /opt/deepanalyze-mcp/releases")
    if listing != package_version():
        problems.append(f"版本目录异常：{listing}")
    # 镜像只应增加应用文件：基础系统已安装的软件包清单必须与基础镜像完全一致。
    packages_image = probe(tag, "rpm -qa | sort")
    packages_base = probe(base, "rpm -qa | sort")
    if packages_image != packages_base:
        changed = sorted(set(packages_image.splitlines()) ^ set(packages_base.splitlines()))
        problems.append(f"镜像改动或新增了系统软件包：{changed[:5]}")
    if probe(tag, "id -u deepanalyze-mcp; id -g deepanalyze-mcp").split() != ["10001", "10001"]:
        problems.append("服务账户 deepanalyze-mcp 的 UID/GID 不是 10001")
    ownership = json.loads(probe_python(tag, OWNERSHIP_SCRIPT))
    if ownership:
        problems.append(f"代码目录属主或权限异常：{ownership}")
    if probe(tag, "readlink -f /opt/deepanalyze-mcp/current/demo/chat/configs") != "/data/configs":
        problems.append("数据链接没有指向 /data")
    local_state = json.loads(probe_python(tag, LOCAL_STATE_SCRIPT))
    if local_state:
        problems.append(f"镜像里带着本机运行数据：{local_state[0]}")
    # 数据目录须整体归服务账户所有且仅其可访问：具名卷首次使用时按这里的属主与权限初始化。
    data_owner = probe(tag, "stat -c '%U %a' /data; stat -c '%U' /data/service/settings.json /data/.deepanalyze-mcp-data")
    if data_owner.splitlines() != ["deepanalyze-mcp 700", "deepanalyze-mcp", "deepanalyze-mcp"]:
        problems.append(f"数据目录的属主或权限异常：{data_owner.splitlines()}")
    if probe(tag, "readlink -f /usr/local/bin/deepanalyze-mcp") != "/opt/deepanalyze-mcp/bin/deepanalyze-mcp":
        problems.append("命令入口链接错误")
    config = info["Config"]
    for name in ("DEEPANALYZE_MCP_PORT", "DEEPANALYZE_MCP_HOST", "DEEPANALYZE_MCP_CONTAINER", "DEEPANALYZE_MCP_DATA_DIR"):
        if not any(item.startswith(name + "=") for item in config.get("Env") or []):
            problems.append(f"镜像缺少环境变量 {name}")
    if (config.get("Entrypoint") or []) != ["deepanalyze-mcp"] or (config.get("Cmd") or []) != ["serve"]:
        problems.append("入口或默认命令不是 deepanalyze-mcp serve")
    if not config.get("Healthcheck"):
        problems.append("镜像没有健康检查")
    if "8300/tcp" not in (config.get("ExposedPorts") or {}):
        problems.append("镜像没有声明 8300 端口")
    base_info = json.loads(docker("image", "inspect", base, capture=True).stdout)[0]
    return {
        "ok": not problems,
        "problems": problems,
        "image_id": info["Id"],
        "size_bytes": info["Size"],
        "base_digest": next(iter(base_info.get("RepoDigests") or []), ""),
        "file_count": manifest["file_count"],
    }


def save_image(tag: str, out: Path) -> None:
    log(f"导出镜像包：{out.name}")
    process = subprocess.Popen(["docker", "image", "save", tag], stdout=subprocess.PIPE)
    with open(out, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0) as compressed:
            assert process.stdout is not None
            shutil.copyfileobj(process.stdout, compressed, COPY_CHUNK)
    if process.wait() != 0:
        raise BuildError("docker save 失败")


def verify_archive(out: Path, tag: str) -> dict:
    """导出的归档必须能被 docker load 识别：兼容清单里恰有本镜像一个标签，且各层文件都在。"""
    with tarfile.open(out, "r:gz") as archive:
        names = set()
        manifest = None
        for member in archive:
            names.add(member.name.lstrip("./"))
            if member.name.lstrip("./") == "manifest.json":
                stream = archive.extractfile(member)
                assert stream is not None
                manifest = json.load(stream)
    if not manifest:
        raise BuildError("导出的镜像包缺少 manifest.json（旧版 Docker 无法导入）")
    entries = [entry for entry in manifest if tag in entry.get("RepoTags") or []]
    if len(entries) != 1:
        raise BuildError(f"镜像包里的标签异常：{[entry.get('RepoTags') for entry in manifest]}")
    missing = [name for name in (entries[0]["Config"], *entries[0]["Layers"]) if name not in names]
    if missing:
        raise BuildError(f"镜像包缺少层文件：{missing[:3]}")
    return {"tags": entries[0]["RepoTags"], "layers": len(entries[0]["Layers"])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 DeepAnalyze MCP 的 Docker 镜像并导出离线镜像包")
    parser.add_argument("--payload", help="已有的 linux-aarch64 安装包（tar.gz）；缺省为 exports/mcp/dist 中与当前源码一致的包")
    parser.add_argument("--base", default=DEFAULT_BASE, help=f"基础镜像，默认 {DEFAULT_BASE}")
    parser.add_argument("--output", default=str(ROOT / "exports" / "mcp" / "dist"), help="产物目录")
    parser.add_argument("--cache", default=str(ROOT / "exports" / "mcp" / "build-cache"), help="构建上下文缓存目录")
    parser.add_argument("--no-save", action="store_true", help="只构建并体检镜像，不导出镜像包")
    parser.add_argument("--skip-verify", action="store_true", help="跳过镜像体检")
    args = parser.parse_args(argv)

    if not shutil.which("docker"):
        print("错误：构建需要 Docker。", file=sys.stderr)
        return 1
    dist = Path(args.output).resolve()
    tag = image_tag(package_version())
    started = time.monotonic()
    try:
        payload = prepare_payload(args.payload, dist)
        build(args.base, payload, Path(args.cache).resolve() / "docker-context", tag)
        report: dict = {"ok": True, "problems": []}
        if not args.skip_verify:
            report = verify_image(tag, args.base, payload)
            print(json.dumps({key: value for key, value in report.items() if key != "ok"}, ensure_ascii=False, indent=2))
            if not report["ok"]:
                for problem in report["problems"]:
                    print(f"  - {problem}", file=sys.stderr)
                return 1
        if not args.no_save:
            out = dist / f"deepanalyze-mcp-{package_version()}-docker-{PLATFORM}.tar.gz"
            save_image(tag, out)
            archive = verify_archive(out, tag)
            digest = sha256_file(out)
            (out.parent / f"{out.name}.sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8")
            log(f"产物：{out.name}（{out.stat().st_size / 1048576:.1f} MB，sha256 {digest[:16]}…，标签 {tag}，{archive['layers']} 层）")
    except (BuildError, subprocess.CalledProcessError, OSError, tarfile.TarError) as error:
        print(f"构建失败：{error}", file=sys.stderr)
        return 1
    log(f"用时 {time.monotonic() - started:.0f} 秒")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
