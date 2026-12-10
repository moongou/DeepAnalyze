"""运行环境与安装体检（供本机、麒麟目标机及安装后校验复用）。

只读检查，不修改配置、不发起外部网络请求、不打印任何密钥。
"""
from __future__ import annotations

import argparse
import ctypes
import importlib
import json
import os
import platform
import shutil
import socket
import sys
import sysconfig
from pathlib import Path

from . import SERVICE_NAME, package_version
from .admin_auth import AdminAuth
from .bootstrap import compat_library_dir
from .layout import link_problems
from .settings import SettingsStore, resolve_app_dir
from .tokens import TokenStore

REQUIRED_IMPORTS = [
    ("mcp", "MCP SDK"),
    ("starlette", "Starlette"),
    ("uvicorn", "Uvicorn"),
    ("pydantic", "Pydantic"),
    ("sqlalchemy", "SQLAlchemy"),
    ("odps", "PyODPS (MaxCompute)"),
    ("pyarrow", "PyArrow"),
    ("pandas", "Pandas"),
    ("numpy", "NumPy"),
    ("scipy", "SciPy"),
    ("sklearn", "scikit-learn"),
    ("lightgbm", "LightGBM（需要 libgomp）"),
    ("matplotlib", "Matplotlib"),
    ("docx", "python-docx"),
    ("pptx", "python-pptx"),
    ("reportlab", "ReportLab (PDF 渲染)"),
    ("openpyxl", "openpyxl"),
    ("jwt", "PyJWT"),
    ("bcrypt", "bcrypt"),
]

OPTIONAL_IMPORTS = [
    ("psycopg2", "PostgreSQL 驱动"),
    ("pymysql", "MySQL 驱动"),
]

# wheels 没有自带、必须由系统（或随包的 runtime/lib/compat）提供的运行库。
SYSTEM_LIBRARIES = ("libstdc++.so.6", "libgcc_s.so.1", "libz.so.1", "libgomp.so.1")
LIBGOMP_HINT = "libgomp.so.1 不可用：请通过 deepanalyze-mcp 启动服务（会自动加入随包的 runtime/lib/compat），或执行 export LD_LIBRARY_PATH=<版本目录>/runtime/lib/compat:$LD_LIBRARY_PATH"

REQUIRED_ASSETS = [
    "VERSION",
    "assets/fonts",
    "assets/report_cover_logo.jpg",
    "API",
]


def _check_imports(items: list[tuple[str, str]], *, required: bool) -> list[dict]:
    results = []
    for module_name, label in items:
        try:
            mod = importlib.import_module(module_name)
            ver = getattr(mod, "__version__", "")
            results.append({"name": f"import:{module_name}", "label": label, "status": "ok", "detail": ver or "已加载"})
        except Exception as exc:
            detail = f"无法导入：{exc}"
            if "libgomp" in str(exc):
                detail += f"。{LIBGOMP_HINT}"
            results.append({
                "name": f"import:{module_name}",
                "label": label,
                "status": "fail" if required else "warn",
                "detail": detail,
            })
    return results


def _check_system_libraries() -> list[dict]:
    if platform.system() != "Linux":
        return []
    results = []
    compat = compat_library_dir()
    for soname in SYSTEM_LIBRARIES:
        try:
            ctypes.CDLL(soname)
            source = "（随包提供）" if soname == "libgomp.so.1" and compat else ""
            results.append({"name": f"library:{soname}", "label": f"系统运行库 {soname}", "status": "ok", "detail": f"可加载{source}"})
        except OSError as exc:
            hint = f"。{LIBGOMP_HINT}" if soname == "libgomp.so.1" else "。请安装系统自带的 GCC 运行库（libstdc++、libgcc）。"
            results.append({
                "name": f"library:{soname}", "label": f"系统运行库 {soname}", "status": "fail",
                "detail": f"无法加载：{exc}{hint}",
            })
    return results


def _check_sysconfig() -> dict:
    """The standalone interpreter records its install prefix; after relocation it must match sys.prefix."""
    libdir = sysconfig.get_config_var("LIBDIR") or ""
    consistent = bool(libdir) and os.path.realpath(libdir).startswith(os.path.realpath(sys.prefix) + os.sep)
    if consistent:
        return {"name": "sysconfig", "label": "解释器路径配置", "status": "ok", "detail": f"prefix {sys.prefix}"}
    return {
        "name": "sysconfig", "label": "解释器路径配置", "status": "warn",
        "detail": f"sysconfig 记录的 LIBDIR 为 {libdir or '（空）'}，与实际位置 {sys.prefix} 不一致；"
                  "重新运行安装包即可校正。仅在需要编译扩展时才有影响。",
    }


def _check_port(host: str, port: int) -> dict:
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        in_use = sock.connect_ex((probe_host, port)) == 0
    return {
        "name": f"port:{port}",
        "label": f"端口 {host}:{port}",
        "status": "ok",
        "detail": "已有进程监听（若服务正在运行属正常）" if in_use else "当前空闲",
        "in_use": in_use,
    }


def run_doctor(*, data_dir: str | None = None, app_dir: str | None = None, check_imports: bool = True) -> dict:
    checks: list[dict] = []
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    checks.append({
        "name": "python",
        "label": "Python 运行时",
        "status": "ok" if sys.version_info >= (3, 11) else "fail",
        "detail": f"Python {py_ver} ({platform.machine()}, {platform.system()}) @ {sys.executable}",
    })
    checks.append(_check_sysconfig())

    if platform.system() == "Linux":
        libc_name, libc_ver = platform.libc_ver()
        checks.append({
            "name": "libc",
            "label": "系统 C 库",
            "status": "ok" if libc_name else "warn",
            "detail": f"{libc_name} {libc_ver}" if libc_name else "无法识别 glibc 版本",
        })

    resolved_app = (Path(os.path.abspath(app_dir)) if app_dir else Path(resolve_app_dir())).resolve()
    release_root = resolved_app.parent.parent
    checks.append({
        "name": "app_dir",
        "label": "应用代码目录",
        "status": "ok" if (resolved_app / "backend.py").is_file() else "fail",
        "detail": str(resolved_app),
    })

    for rel in REQUIRED_ASSETS:
        target = release_root / rel
        exists = target.exists()
        detail = str(target)
        if rel == "assets/fonts" and target.is_dir():
            fonts = list(target.glob("*.ttf"))
            exists = len(fonts) > 0
            detail = f"{len(fonts)} 个字体文件（{target}）"
        checks.append({
            "name": f"asset:{rel}",
            "label": f"随包资源 {rel}",
            "status": "ok" if exists else "fail",
            "detail": detail if exists else f"缺失：{target}",
        })

    web_index = release_root / "web" / "index.html"
    checks.append({
        "name": "web_ui",
        "label": "管理页静态文件",
        "status": "ok" if web_index.is_file() else "warn",
        "detail": str(web_index) if web_index.is_file() else f"未找到 {web_index}（管理页将返回 503）",
    })

    resolved_data = data_dir or os.environ.get("DEEPANALYZE_MCP_DATA_DIR", "").strip()
    if not resolved_data:
        checks.append({
            "name": "data_dir",
            "label": "数据目录",
            "status": "fail",
            "detail": "未指定 --data-dir 且未设置 DEEPANALYZE_MCP_DATA_DIR",
        })
    else:
        data_path = Path(resolved_data).resolve()
        writable = data_path.is_dir() and os.access(data_path, os.W_OK)
        usage = shutil.disk_usage(data_path) if data_path.exists() else None
        free_gb = (usage.free / (1024**3)) if usage else 0.0
        checks.append({
            "name": "data_dir",
            "label": "数据目录",
            "status": "ok" if writable and free_gb >= 0.5 else ("warn" if writable else "fail"),
            "detail": f"{data_path}（可用 {free_gb:.1f} GB）" if usage else f"目录不存在或不可写：{data_path}",
        })

        problems = link_problems(release_root, data_path)
        checks.append({
            "name": "data_links",
            "label": "数据外置软链接",
            "status": "ok" if not problems else "fail",
            "detail": "全部链接完整且指向数据目录" if not problems else "; ".join(problems),
        })

        try:
            store = SettingsStore(data_path)
            settings = store.load()
            checks.append({
                "name": "settings",
                "label": "服务配置",
                "status": "ok",
                "detail": f"监听 {settings.host}:{settings.port}"
                + (f"（管理端口 {settings.admin_port}）" if settings.admin_port else "")
                + f"，归属账户 {settings.owner}",
            })
            checks.append(_check_port(settings.host, settings.port))
            if settings.admin_port:
                checks.append(_check_port(settings.host, settings.admin_port))

            admin = AdminAuth(settings.service_dir)
            tokens = TokenStore(settings.service_dir / "tokens.json")
            active_tokens = sum(1 for r in tokens.list() if not r.get("revoked_at"))
            checks.append({
                "name": "auth",
                "label": "管理员与访问令牌",
                "status": "ok",
                "detail": f"管理员口令{'已设置' if admin.is_configured() else '未初始化'} · 有效令牌 {active_tokens} 个",
            })
        except Exception as exc:
            checks.append({"name": "settings", "label": "服务配置", "status": "fail", "detail": str(exc)})

    if check_imports:
        checks.extend(_check_system_libraries())
        checks.extend(_check_imports(REQUIRED_IMPORTS, required=True))
        checks.extend(_check_imports(OPTIONAL_IMPORTS, required=False))

    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]
    return {
        "service": SERVICE_NAME,
        "version": package_version(),
        "ok": len(failed) == 0,
        "summary": {"total": len(checks), "ok": len(checks) - len(failed) - len(warned), "warn": len(warned), "fail": len(failed)},
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deepanalyze-mcp doctor", description="检查 DeepAnalyze MCP 运行环境与目录状态")
    parser.add_argument("--data-dir", help="数据目录路径")
    parser.add_argument("--app-dir", help="应用代码目录（demo/chat）")
    parser.add_argument("--no-imports", action="store_true", help="跳过依赖模块导入检查")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args(argv)

    report = run_doctor(data_dir=args.data_dir, app_dir=args.app_dir, check_imports=not args.no_imports)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{report['service']} {report['version']} 环境自检")
        print("-" * 60)
        tag = {"ok": "通过", "warn": "提示", "fail": "失败"}
        for item in report["checks"]:
            print(f"[{tag[item['status']]}] {item['label']}: {item['detail']}")
        print("-" * 60)
        s = report["summary"]
        print(f"合计：{s['ok']} 通过，{s['warn']} 提示，{s['fail']} 失败")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
