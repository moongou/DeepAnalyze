"""安装器与管理命令使用的随包小工具（由随包解释器执行，不依赖任何第三方库）。

用法：python install_helper.py <命令> [参数...]
  manifest FIELD...        读取包清单字段
  smoke                    解释器与关键标准库、系统运行库、核心第三方库导入检查
  port-free HOST PORT...   测试端口是否可绑定
  settings FIELD...        读取数据目录内保存的服务设置
  health TIMEOUT           等待服务健康检查通过（两个端口都检查）
  setup-token              尚未设置管理员口令时打印一次性设置令牌
  verify DIR               校验解包目录中的 SHA256SUMS（系统没有 sha256sum 时使用）
"""
from __future__ import annotations

import ctypes
import hashlib
import importlib
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

CORE_LIBRARIES = ("numpy", "pandas", "pyarrow", "sqlalchemy", "matplotlib", "mcp", "odps", "uvicorn", "lightgbm", "pydantic")
SYSTEM_LIBRARIES = ("libstdc++.so.6", "libgcc_s.so.1", "libz.so.1")


def _settings_path() -> str:
    return os.path.join(os.environ.get("DEEPANALYZE_MCP_DATA_DIR", ""), "service", "settings.json")


# 监听项可以被环境变量接管（容器镜像以此固定容器内端口），规则与 mcp_service.settings 一致。
ENV_OVERRIDES = {"host": "DEEPANALYZE_MCP_HOST", "port": "DEEPANALYZE_MCP_PORT", "admin_port": "DEEPANALYZE_MCP_ADMIN_PORT"}


def _load_settings() -> dict:
    with open(_settings_path(), encoding="utf-8") as handle:
        return json.load(handle)


def _effective() -> dict:
    """Saved settings with the listen items the environment takes over applied."""
    settings = dict(_load_settings())
    for key, name in ENV_OVERRIDES.items():
        value = os.environ.get(name, "").strip()
        if value:
            settings[key] = value if key == "host" else int(value)
    return settings


def cmd_manifest(argv: list[str]) -> int:
    with open(argv[0], encoding="utf-8") as handle:
        manifest = json.load(handle)
    for name in argv[1:]:
        value = manifest
        for part in name.split("."):
            value = value[part]
        print(json.dumps(value, ensure_ascii=False))
    return 0


def cmd_smoke(argv: list[str]) -> int:
    failures: list[str] = []
    for module in ("ssl", "ctypes", "sqlite3", "zlib", "bz2", "lzma", "hashlib", "decimal", "multiprocessing", "socket"):
        try:
            importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"标准库 {module}: {type(exc).__name__}: {exc}")
    # 这些是 Linux 的 ELF 运行库；macOS 测试包由系统提供等价库，不做此项检查。
    if sys.platform.startswith("linux"):
        for name in SYSTEM_LIBRARIES:
            try:
                ctypes.CDLL(name)
            except OSError as exc:
                failures.append(f"系统运行库 {name} 无法加载：{exc}")
    if len(argv) > 0 and argv[0] == "full":
        for name in CORE_LIBRARIES:
            try:
                importlib.import_module(name)
            except Exception as exc:  # noqa: BLE001
                failures.append(f"依赖库 {name}: {type(exc).__name__}: {str(exc)[:300]}")
    if failures:
        print("解释器自检未通过：")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("解释器自检通过")
    return 0


def cmd_port_free(argv: list[str]) -> int:
    host, ports = argv[0], [int(item) for item in argv[1:]]
    bind_host = "0.0.0.0" if host in ("", "0.0.0.0", "::") else host
    blocked = []
    for port in ports:
        family = socket.AF_INET6 if ":" in bind_host else socket.AF_INET
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((bind_host, port))
            except OSError as exc:
                blocked.append(f"{port}（{exc.strerror or exc}）")
    if blocked:
        print("，".join(blocked))
        return 1
    return 0


def cmd_settings(argv: list[str]) -> int:
    settings = _effective()
    print(json.dumps({name: settings.get(name) for name in argv} if argv else settings, ensure_ascii=False))
    return 0


def _probe(host: str, port: int) -> tuple[bool, str]:
    address = "127.0.0.1" if host in ("", "0.0.0.0", "::") else host
    try:
        with urllib.request.urlopen(f"http://{address}:{port}/healthz", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return False, str(exc)
    return payload.get("status") == "ok", json.dumps(payload, ensure_ascii=False)


def cmd_health(argv: list[str]) -> int:
    timeout = float(argv[0]) if argv else 180
    deadline = time.monotonic() + timeout
    last = ""
    while True:
        try:
            settings = _effective()
            ports = [("all", int(settings["port"]))]
            if settings.get("admin_port"):
                ports.append(("admin", int(settings["admin_port"])))
            results = [_probe(str(settings.get("host") or "0.0.0.0"), port) for _, port in ports]
            if all(ok for ok, _ in results):
                print(results[0][1])
                return 0
            last = "；".join(text for _, text in results)
        except (OSError, ValueError, KeyError) as exc:
            last = str(exc)
        if time.monotonic() >= deadline:
            print(f"等待 {int(timeout)} 秒后服务仍未就绪：{last}", file=sys.stderr)
            return 1
        time.sleep(1)


def cmd_verify(argv: list[str]) -> int:
    """Fallback for systems without sha256sum/shasum: check every file listed in SHA256SUMS."""
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    root = Path(argv[0])
    entries: list[tuple[str, str]] = []
    with open(root / "SHA256SUMS", encoding="utf-8") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if line:
                digest, name = line.split("  ", 1)
                entries.append((digest, name))

    def check(entry: tuple[str, str]) -> str:
        digest, name = entry
        path = root / name
        if not path.is_file():
            return f"缺失：{name}"
        hasher = hashlib.sha256()
        with open(path, "rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                hasher.update(chunk)
        return "" if hasher.hexdigest() == digest else f"被改动：{name}"

    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
        problems = [item for item in pool.map(check, entries) if item]
    if problems:
        print("安装包校验失败：")
        for item in problems[:50]:
            print(f"  - {item}")
        return 1
    return 0


def cmd_setup_token(argv: list[str]) -> int:
    """Print the one-time setup token while no administrator password exists (nothing otherwise)."""
    service_dir = os.path.join(os.environ.get("DEEPANALYZE_MCP_DATA_DIR", ""), "service")
    token_path, admin_path = os.path.join(service_dir, "setup.token"), os.path.join(service_dir, "admin.json")
    if not os.path.isfile(token_path) or os.path.isfile(admin_path):
        return 0
    with open(token_path, encoding="utf-8") as handle:
        token = json.load(handle).get("token") or ""
    if token:
        print(token)
    return 0


COMMANDS = {
    "manifest": cmd_manifest,
    "smoke": cmd_smoke,
    "port-free": cmd_port_free,
    "settings": cmd_settings,
    "health": cmd_health,
    "setup-token": cmd_setup_token,
    "verify": cmd_verify,
}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in COMMANDS:
        print(__doc__, file=sys.stderr)
        return 64
    return COMMANDS[argv[1]](argv[2:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
