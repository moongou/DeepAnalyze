#!/usr/bin/env python3
"""安装包体检：不落盘解包，顺序读取 tar.gz 逐项核对。

    python packaging/mcp/verify_package.py <包.tar.gz | 包.run> [--json] [--no-secrets]

检查项：
  1. 归档结构：唯一顶层目录，含 install.sh、package.env、manifest.json、SHA256SUMS；
  2. 完整性：SHA256SUMS 覆盖归档内全部普通文件且摘要一致，没有多余或缺失的文件；
  3. 清单一致：manifest.json 与 package.env 的版本、平台、字节数一致；
  4. 二进制：全部为 aarch64；glibc、libstdc++ 符号版本不超过目标系统上限；
  5. 不应分发的内容：模型权重、账号数据、node_modules、.git、缓存、字节码；
  6. 不含构建机的绝对路径，不含疑似密钥的内容；
  7. 本机配置中已有的密钥（读出后只用于比对，不输出）不出现在包内任何文件中；
  8. 依赖排除规则生效（例如 CUDA 通信库）；
  9. 来源文件被 git 忽略的本机数据（账户库、生成的报告、缓存等）不出现在包内。

对 ``.run`` 只校验自解压头记录的摘要与尾部数据是否一致；完整检查请对 tar.gz 进行。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import struct
import subprocess
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from elfinfo import parse_elf  # noqa: E402

MARKER = b"__DEEPANALYZE_MCP_PAYLOAD_BELOW__"
# 麒麟 V10（glibc 2.28、GCC 8 系运行库）能够提供的符号版本上限；超出即判定不兼容。
TARGET_LIMITS = {"GLIBC": (2, 28), "GLIBCXX": (3, 4, 25), "CXXABI": (1, 3, 11), "GCC": (7, 0, 0)}
EXPECTED_MACHINE = "aarch64"
FORBIDDEN_DIR_NAMES = {"node_modules", ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv"}
# 应用代码目录内不应出现的数据（stage.py 已排除；这里确认打包结果）。
FORBIDDEN_APP_ENTRIES = (
    "release/demo/chat/configs", "release/demo/chat/workspace", "release/demo/chat/projects",
    "release/demo/chat/deepanalyze.db", "release/demo/chat/logs", "release/demo/chat/yutu_backups",
    "release/demo/chat/frontend", "release/mcp_service/web/node_modules", "release/mcp_service/tests",
    # API/workspace 是独立 API 服务的本机运行数据（账户库、审计库、生成的报告），分析链不读取它。
    "release/API/workspace",
)
WEIGHT_SUFFIXES = (".safetensors", ".pt", ".pth", ".onnx", ".gguf", ".h5", ".hdf5", ".pb", ".ckpt", ".msgpack", ".tflite")
# 需要整文件读入的文本上限；更大的文本只扫描开头部分。
TEXT_SCAN_LIMIT = 16 * 1024 * 1024
# 需要解析的 ELF 上限（包内最大的二进制约 270 MB）。
ELF_PARSE_LIMIT = 512 * 1024 * 1024
SYSTEM_LIBRARIES = ("libstdc++.so.6", "libgcc_s.so.1", "libz.so.1", "libgomp.so.1", "libresolv.so.2", "libcrypt.so.1")
SECRET_PATTERNS = {
    "MCP 访问令牌": re.compile(rb"dam_[0-9a-f]{12}_[0-9a-f]{64}"),
    "OpenAI 风格密钥": re.compile(rb"\bsk-[A-Za-z0-9_-]{32,}"),
    "阿里云 AccessKey ID": re.compile(rb"\bLTAI[A-Za-z0-9]{12,20}\b"),
    # 只匹配头部之后紧跟长串 base64 的私钥；库代码里的 PEM 头部常量不会命中。
    "私钥": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/=]{40,}"),
}
# 构建机自身的路径（当前用户的主目录、本仓库目录）；第三方包文档里示例性的路径不算。
BUILD_PATH_PATTERNS = {
    "构建机用户目录": re.compile(re.escape(str(Path.home()) + "/").encode("utf-8")),
    "本仓库目录": re.compile(re.escape(f"{ROOT.parent.name}/{ROOT.name}").encode("utf-8")),
}
# 已知且有意保留的本机路径。安装器会把 sysconfig 数据改写为目标机上的真实路径；
# agent_utils.py 属于不改动的应用源码。
BUILD_PATH_ALLOWED = {
    "release/runtime/lib/python3.12/_sysconfigdata__linux_aarch64-linux-gnu.py":
        "解释器在构建机上的安装前缀（安装时由安装器改写为版本目录下的 runtime）",
    "release/runtime/lib/python3.12/_sysconfigdata__darwin_darwin.py":
        "解释器在构建机上的安装前缀（安装时由安装器改写为版本目录下的 runtime）",
    "release/demo/chat/agent_utils.py": "应用源码中已有的字体回退路径（未改动；目标机上回退到发布目录内的 assets/fonts）",
}
# 带 ELF 魔数但不是可加载目标的第三方测试数据（例如 TBB 的 OpenCL 预编译内核样例）。
NON_RUNTIME_ELF_HINTS = ("/test/", "/tests/")
DELIVERY_PLATFORM = "linux-aarch64"
REQUIRED_FILES = ("install.sh", "package.env", "manifest.json", "deepanalyze-mcp.sh", "deepanalyze-mcp.service",
                  "release/VERSION", "release/web/index.html", "release/demo/chat/backend.py",
                  "release/mcp_service/__main__.py")
DELIVERY_ONLY_FILES = ("release/runtime/lib/compat/libgomp.so.1",)
MACHO_MAGIC = (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe")
MACHO_ARM64 = 0x0100000C


def load_known_secrets(root: Path) -> tuple[list[bytes], list[str]]:
    """Secrets from this machine's configuration files, used only to prove that they are absent.

    Returns the values to search for (never printed) and one ``文件:字段(长度)`` description each.
    """
    secret_key = re.compile(r"key|secret|password|token|authorization|access_id", re.I)
    values: list[bytes] = []
    descriptions: list[str] = []
    seen: set[bytes] = set()

    def add(value: str, source: str) -> None:
        encoded = value.encode("utf-8")
        if len(value) >= 12 and encoded not in seen:
            seen.add(encoded)
            values.append(encoded)
            descriptions.append(f"{source}(长度 {len(value)})")

    for path in [*root.glob("demo/chat/configs/*/*.json"), *root.glob("exports/mcp/*/configs/*/*.json")]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        stack = [payload]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                for key, value in item.items():
                    if key == "headers" and isinstance(value, dict):
                        for name, header in value.items():
                            if isinstance(header, str):
                                add(header, f"{path.name}:headers.{name}")
                        continue
                    if isinstance(value, str) and secret_key.search(str(key)):
                        add(value, f"{path.name}:{key}")
                    else:
                        stack.append(value)
            elif isinstance(item, list):
                stack.extend(item)
    return values, descriptions


def load_ignored_source_paths(root: Path) -> set[str] | None:
    """Package paths whose source file git ignores, i.e. local state that must never ship.

    Returns ``None`` when the checkout cannot be queried, in which case the check is skipped.
    """
    try:
        completed = subprocess.run(
            ["git", "ls-files", "--others", "--ignored", "--exclude-standard", "--",
             "demo/chat", "API", "mcp_service", "assets"],
            cwd=root, capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return {f"release/{name}" for name in completed.stdout.splitlines() if name}


def version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


class TarCheck:
    def __init__(self, root_name: str, secrets: list[bytes], ignored: set[str] | None = None):
        self.prefix = root_name + "/"
        self.secrets = secrets
        self.ignored = ignored
        self.problems: list[str] = []
        self.notes: list[str] = []
        self.noted: set[str] = set()
        self.files = 0
        self.bytes = 0
        self.largest: list[tuple[int, str]] = []
        self.sums: dict[str, str] = {}
        self.seen: set[str] = set()
        self.symlinks: list[tuple[str, str]] = []
        self.metadata: dict[str, bytes] = {}
        self.secret_files: dict[str, set[str]] = {}
        # 由归档靠前的 package.env 给出；交付包才做 ELF 与运行库检查，macOS 包只用于本机演练。
        self.platform = DELIVERY_PLATFORM

    def problem(self, message: str) -> None:
        self.problems.append(message)

    def read_member(self, relative: str, stream) -> None:
        hasher = hashlib.sha256()
        size = 0
        head = b""
        chunks: list[bytes] = []
        carry = b""
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(chunk)
            if not head:
                head = chunk[:8192]
            limit = ELF_PARSE_LIMIT if head[:4] == b"\x7fELF" else TEXT_SCAN_LIMIT
            if size + len(chunk) <= limit:
                chunks.append(chunk)
            elif size < limit:
                chunks.append(chunk[: limit - size])
            size += len(chunk)
            # 密钥可能跨块：用上一块的尾部与本块开头拼成窗口再比对一次。
            for index, secret in enumerate(self.secrets):
                if secret in chunk or secret in carry + chunk[: max(len(secret) - 1, 1)]:
                    self.secret_files.setdefault(f"#{index + 1}", set()).add(relative)
            carry = chunk[-64:]
        self.files += 1
        self.bytes += size
        self.largest.append((size, relative))
        digest = hasher.hexdigest()

        if relative == "SHA256SUMS":
            for line in b"".join(chunks).splitlines():
                if b"  " in line:
                    expected, listed = line.split(b"  ", 1)
                    self.sums[listed.decode("utf-8")] = expected.decode()
        elif relative in ("manifest.json", "package.env"):
            self.metadata[relative] = b"".join(chunks)
            if relative == "package.env":
                declared = re.search(rb"^PACKAGE_PLATFORM='(.*)'$", b"".join(chunks), re.M)
                if declared:
                    self.platform = declared.group(1).decode("utf-8")
        if self.sums.get(relative, digest) != digest:
            self.problem(f"文件摘要与 SHA256SUMS 不一致：{relative}")

        # 模型权重检查：第三方包自带的测试样例不算；Python 的 .pth 是文本路径配置，PyTorch 的 .pth 才是权重。
        if relative.endswith(WEIGHT_SUFFIXES) and "tests" not in Path(relative).parts[:-1]:
            if not relative.endswith(".pth") or b"\0" in head or head[:2] in (b"PK", b"\x80"):
                self.problem(f"疑似模型权重文件：{relative}")

        if head[:4] == b"\x7fELF":
            if self.platform != DELIVERY_PLATFORM:
                return
            try:
                info = parse_elf(b"".join(chunks), Path(relative))
            except (struct.error, IndexError, UnicodeDecodeError):
                info = None
            if info is None:
                if any(hint in relative for hint in NON_RUNTIME_ELF_HINTS):
                    self.notes.append(f"{relative}：第三方包自带的测试数据（非运行库），不做架构检查")
                else:
                    self.problem(f"无法解析的 ELF 文件：{relative}")
                return
            if info.machine != EXPECTED_MACHINE:
                self.problem(f"非 {EXPECTED_MACHINE} 二进制：{relative}（{info.machine}）")
            for family, limit in TARGET_LIMITS.items():
                required = info.versions.get(family)
                if required and version_key(required) > limit:
                    self.problem(f"{relative} 需要 {family}_{required}，高于目标系统上限")
            return
        if head[:4] in MACHO_MAGIC:
            if self.platform == DELIVERY_PLATFORM:
                self.problem(f"交付包内出现 macOS 二进制：{relative}")
            elif int.from_bytes(head[4:8], "little") != MACHO_ARM64:
                self.problem(f"非 arm64 的 macOS 二进制：{relative}")
            return
        if b"\0" in head:
            return
        text = b"".join(chunks)
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                self.problem(f"疑似{label}：{relative}")
        for label, pattern in BUILD_PATH_PATTERNS.items():
            if pattern.search(text):
                if relative in BUILD_PATH_ALLOWED:
                    if relative not in self.noted:
                        self.noted.add(relative)
                        self.notes.append(f"{relative}：{BUILD_PATH_ALLOWED[relative]}")
                else:
                    self.problem(f"含构建机路径（{label}）：{relative}")

    def run(self, tar_path: Path) -> dict:
        started = time.monotonic()
        with tarfile.open(tar_path, mode="r|gz") as archive:
            for member in archive:
                name = member.name
                if name in (self.prefix[:-1], "./" + self.prefix[:-1]):
                    continue
                if not name.startswith(self.prefix):
                    self.problem(f"归档内存在顶层目录之外的条目：{name}")
                    continue
                relative = name[len(self.prefix):]
                parts = Path(relative).parts
                if relative.startswith("/") or ".." in parts:
                    self.problem(f"非法路径：{name}")
                    continue
                if member.isdir():
                    if any(part in FORBIDDEN_DIR_NAMES for part in parts):
                        self.problem(f"不应出现的目录：{relative}")
                    continue
                if member.issym():
                    self.symlinks.append((relative, member.linkname))
                    continue
                if not member.isfile():
                    self.problem(f"不支持的归档条目类型：{name}")
                    continue
                self.seen.add(relative)
                local_data = relative in FORBIDDEN_APP_ENTRIES or any(relative.startswith(item + "/") for item in FORBIDDEN_APP_ENTRIES)
                if local_data:
                    self.problem(f"不应随包分发的账号数据或开发文件：{relative}")
                elif self.ignored is not None and relative in self.ignored:
                    self.problem(f"来源文件被 git 忽略，属于本机数据，不应随包分发：{relative}")
                if any(part in FORBIDDEN_DIR_NAMES for part in parts):
                    self.problem(f"不应出现的文件位于被禁止的目录：{relative}")
                if Path(relative).name == ".DS_Store":
                    self.problem(f"不应出现的系统文件：{relative}")
                if relative.endswith((".pyc", ".pyo")):
                    self.problem(f"不应包含字节码缓存：{relative}")
                stream = archive.extractfile(member)
                if stream is None:
                    self.problem(f"无法读取归档条目：{relative}")
                    continue
                self.read_member(relative, stream)

        missing = sorted(set(self.sums) - self.seen)
        # manifest.json 与 SHA256SUMS 自身不列入校验清单。
        extra = sorted(name for name in self.seen if name not in self.sums and name not in ("SHA256SUMS", "manifest.json"))
        if not self.sums:
            self.problem("找不到 SHA256SUMS（它必须位于归档靠前的位置）")
        if missing:
            self.problem(f"SHA256SUMS 列出但归档内缺失的文件：{missing[:10]}（共 {len(missing)} 个）")
        if extra:
            self.problem(f"归档内存在未列入 SHA256SUMS 的文件：{extra[:10]}（共 {len(extra)} 个）")
        for relative, target in self.symlinks:
            if target.startswith("/"):
                self.problem(f"符号链接使用了绝对路径：{relative} -> {target}")
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(relative), target))
            if resolved.startswith(".."):
                self.problem(f"符号链接指向包外：{relative} -> {target}")
        for required in REQUIRED_FILES + (DELIVERY_ONLY_FILES if self.platform == DELIVERY_PLATFORM else ()):
            if required not in self.seen:
                self.problem(f"缺少安装所需文件：{required}")
        if any("nvidia" in name.lower() for name in self.seen):
            self.problem("依赖树中仍然包含已排除的 NVIDIA CUDA 库")
        for index, files in self.secret_files.items():
            self.problem(f"本机配置中的密钥 {index} 出现在包内 {len(files)} 个文件中，例如：{sorted(files)[:3]}")

        manifest = self.read_manifest()
        self.largest.sort(reverse=True)
        elf = manifest.get("elf", {})
        return {
            "ok": not self.problems,
            "archive": tar_path.name,
            "problems": self.problems,
            "notes": self.notes,
            "summary": {
                "version": manifest.get("version"),
                "platform": manifest.get("platform"),
                "files": self.files,
                "size_mb": round(self.bytes / 1048576),
                "symlinks": len(self.symlinks),
                "glibc_max": elf.get("glibc_max"),
                "system_symbol_versions": elf.get("system_symbol_versions"),
                "system_libraries_required": sorted(name for name in (elf.get("needed_sonames") or {}) if name in SYSTEM_LIBRARIES),
                "known_secrets_checked": len(self.secrets),
                "ignored_source_files_checked": len(self.ignored) if self.ignored is not None else "未比对（当前目录无法用 git 查询）",
                "largest_files": [f"{size / 1048576:.0f} MB {name}" for size, name in self.largest[:6]],
                "seconds": round(time.monotonic() - started, 1),
            },
        }

    def read_manifest(self) -> dict:
        try:
            manifest = json.loads(self.metadata.get("manifest.json", b"{}").decode("utf-8"))
            env = {}
            for line in self.metadata.get("package.env", b"").decode("utf-8").splitlines():
                if "=" in line:
                    key, value = line.split("=", 1)
                    env[key] = value.strip("'")
            if env.get("PACKAGE_VERSION") != manifest.get("version"):
                self.problem("package.env 与 manifest.json 的版本不一致")
            if env.get("PACKAGE_PLATFORM") != manifest.get("platform"):
                self.problem("package.env 与 manifest.json 的平台不一致")
            if int(env.get("PACKAGE_SIZE_BYTES", "0")) != manifest.get("size_bytes"):
                self.problem("package.env 与 manifest.json 的字节数不一致")
            if manifest.get("platform") != self.platform:
                self.problem(f"package.env 与 manifest.json 的平台不一致：{manifest.get('platform')} 对 {self.platform}")
            if manifest.get("platform") not in (DELIVERY_PLATFORM, "macos-arm64"):
                self.problem(f"未知的平台：{manifest.get('platform')}")
            if manifest.get("file_count") != len(self.sums):
                self.problem(f"清单文件数 {manifest.get('file_count')} 与 SHA256SUMS 条目数 {len(self.sums)} 不一致")
            return manifest
        except (ValueError, UnicodeDecodeError) as error:
            self.problem(f"清单无法解析：{error}")
            return {}


def verify_tar(tar_path: Path, secrets: list[bytes], ignored: set[str] | None = None) -> dict:
    root_name = tar_path.name[: -len(".tar.gz")] if tar_path.name.endswith(".tar.gz") else tar_path.stem
    return TarCheck(root_name, secrets, ignored).run(tar_path)


def verify_run(run_path: Path) -> dict:
    """Check that the payload appended to the self-extracting header matches the digest it declares."""
    hasher = hashlib.sha256()
    with open(run_path, "rb") as handle:
        header = handle.read(1 << 20)
        position = header.find(MARKER + b"\n")
        if position < 0:
            return {"ok": False, "archive": run_path.name, "problems": ["找不到数据起始标记"], "summary": {}}
        text = header[:position].decode("utf-8", "replace")
        declared = re.search(r"^PACKAGE_SHA256='([0-9a-f]{64})'$", text, re.M)
        version = re.search(r"^PACKAGE_VERSION='(.*)'$", text, re.M)
        hasher.update(header[position + len(MARKER) + 1:])
        for chunk in iter(lambda: handle.read(1 << 22), b""):
            hasher.update(chunk)
    actual = hasher.hexdigest()
    ok = bool(declared) and actual == declared.group(1)
    return {
        "ok": ok,
        "archive": run_path.name,
        "problems": [] if ok else ["自解压头记录的摘要与实际数据不一致（文件损坏或被改动）"],
        "summary": {"version": version.group(1) if version else "", "payload_sha256": actual,
                    "file_mb": round(run_path.stat().st_size / 1048576, 1)},
    }


def verify(path: Path, *, secrets: list[bytes] | None = None) -> dict:
    if path.name.endswith(".run"):
        return verify_run(path)
    local = secrets is None
    return verify_tar(path, load_known_secrets(ROOT)[0] if local else secrets,
                      load_ignored_source_paths(ROOT) if local else None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DeepAnalyze MCP 安装包体检")
    parser.add_argument("package", help="要检查的 .tar.gz 或 .run 文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    parser.add_argument("--no-secrets", action="store_true", help="跳过与本机配置中密钥的比对")
    args = parser.parse_args(argv)
    path = Path(args.package).resolve()
    local = not args.no_secrets and not path.name.endswith(".run")
    secrets, descriptions = load_known_secrets(ROOT) if local else ([], [])
    if path.name.endswith(".run"):
        report = verify_run(path)
    else:
        report = verify_tar(path, secrets, load_ignored_source_paths(ROOT) if local else None)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"安装包：{report['archive']}")
        for key, value in report["summary"].items():
            print(f"  {key}: {value}")
        if descriptions:
            print(f"  已比对的本机密钥（只显示来源字段与长度）：{', '.join(descriptions)}")
        for note in report.get("notes", []):
            print(f"  说明：{note}")
        if report["ok"]:
            print("体检通过")
        else:
            print("体检未通过：")
            for item in report["problems"]:
                print(f"  - {item}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
