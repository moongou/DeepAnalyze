"""统一运维命令行入口：start / doctor / smoke / configure / token / relink / reset-admin。"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import SERVICE_NAME, package_version
from .admin_auth import AdminAuth
from .layout import ensure_data_links
from .settings import SettingsStore, describe_settings, resolve_app_dir
from .tokens import TokenStore


def _data_dir(explicit: str | None) -> Path:
    value = explicit or os.environ.get("DEEPANALYZE_MCP_DATA_DIR", "").strip()
    if not value:
        raise SystemExit("错误：必须提供 --data-dir 或设置 DEEPANALYZE_MCP_DATA_DIR。")
    return Path(value).resolve()


def _cmd_token(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="deepanalyze-mcp token", description="离线管理 MCP 访问令牌")
    parser.add_argument("--data-dir", help="数据目录")
    sub = parser.add_subparsers(dest="action", required=True)

    p_create = sub.add_parser("create", help="创建新访问令牌（仅打印一次明文）")
    p_create.add_argument("--name", required=True, help="令牌名称")
    p_create.add_argument("--days", type=int, default=0, help="有效天数（0 表示不过期）")

    sub.add_parser("list", help="列出所有令牌")

    p_revoke = sub.add_parser("revoke", help="撤销指定令牌")
    p_revoke.add_argument("token_id", help="令牌 ID")

    args = parser.parse_args(argv)
    settings = SettingsStore(_data_dir(args.data_dir)).initialize()
    store = TokenStore(settings.service_dir / "tokens.json")

    if args.action == "create":
        expires_at = (time.time() + args.days * 86400) if args.days and args.days > 0 else None
        created = store.create(args.name, expires_at=expires_at)
        print(f"id: {created['record']['id']}")
        print(f"name: {created['record']['name']}")
        print(f"token: {created['token']}")
        return 0

    if args.action == "list":
        records = store.list()
        if not records:
            print("（无令牌）")
            return 0
        for rec in records:
            status = "已撤销" if rec.get("revoked_at") else "有效"
            print(f"{rec['id']}  [{status}]  {rec['name']}")
        return 0

    if args.action == "revoke":
        rec = store.revoke(args.token_id)
        print(f"已撤销：{rec['id']} ({rec['name']})")
        return 0
    return 2


def _app_dir(explicit: str | None) -> Path:
    """显式给出的应用目录（相对当前目录解析）优先；否则按默认规则（本包旁的 demo/chat）。"""
    return Path(os.path.abspath(explicit)) if explicit else Path(resolve_app_dir())


def _cmd_relink(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="deepanalyze-mcp relink", description="建立或修复版本目录到数据目录的软链接")
    parser.add_argument("--data-dir", required=True, help="目标数据目录")
    parser.add_argument("--app-dir", help="应用代码目录（demo/chat）")
    parser.add_argument("--force", action="store_true", help="强制更新已存在的软链接目标")
    parser.add_argument("--relative", action="store_true", help="使用相对路径的软链接（整个安装目录可整体移动）")
    args = parser.parse_args(argv)
    release_root = _app_dir(args.app_dir).resolve().parent.parent
    changed = ensure_data_links(
        release_root, Path(args.data_dir).resolve(), relink=args.force, relative=args.relative,
    )
    print(f"数据链接检查完成，更新 {len(changed)} 项。")
    return 0


def _cmd_configure(argv: list[str]) -> int:
    """Install-time access to service/settings.json: apply the given values, print the result."""
    parser = argparse.ArgumentParser(
        prog="deepanalyze-mcp configure",
        description="在服务启动之前读取或修改数据目录内保存的服务设置；未给出的项保持原值。",
    )
    parser.add_argument("--data-dir", help="数据目录")
    for flag in ("host", "port", "admin-port", "public-base-url", "owner", "log-level"):
        parser.add_argument(f"--{flag}")
    parser.add_argument("--max-concurrent-runs", type=int)
    parser.add_argument("--run-timeout-minutes", type=int)
    parser.add_argument("--show", action="store_true", help="只打印当前设置，不做修改")
    args = parser.parse_args(argv)

    # 安装环境里可能带有 DEEPANALYZE_MCP_* 变量；这里只读写设置文件本身，不让环境变量介入。
    store = SettingsStore(_data_dir(args.data_dir), environ={})
    effective = store.initialize()
    changes = {
        key: value for key, value in {
            "host": args.host,
            "port": args.port,
            "admin_port": None if args.admin_port in (None, "", 0) else args.admin_port,
            "public_base_url": args.public_base_url,
            "owner": args.owner,
            "max_concurrent_runs": args.max_concurrent_runs,
            "run_timeout_minutes": args.run_timeout_minutes,
            "log_level": args.log_level,
        }.items() if value is not None
    }
    if changes and not args.show:
        effective, _changed = store.update(changes)
    print(json.dumps(describe_settings(effective), ensure_ascii=False))
    return 0


def _cmd_reset_admin(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="deepanalyze-mcp reset-admin", description="重置管理员口令并重新生成一次性设置令牌")
    parser.add_argument("--data-dir", help="数据目录")
    parser.add_argument("--yes", action="store_true", help="确认执行重置")
    args = parser.parse_args(argv)
    if not args.yes:
        raise SystemExit("安全确认：重置管理员口令请显式加上 --yes。")
    settings = SettingsStore(_data_dir(args.data_dir)).initialize()
    admin_file = settings.service_dir / "admin.json"
    if admin_file.exists():
        admin_file.unlink()
    token = AdminAuth(settings.service_dir).ensure_setup_token()
    print("已清除原管理员口令并生成新的一次性设置令牌：")
    print(f"  setup_token: {token}")
    print(f"  文件位置: {settings.service_dir / 'setup.token'}")
    print("请在浏览器打开管理页完成重新设置；若服务正在运行，请重启以清除内存中的旧登录会话。")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(f"{SERVICE_NAME} {package_version()}")
        print("用法：python -m mcp_service.cli <命令> [参数]")
        print("")
        print("可用命令：")
        print("  start        启动 MCP 与管理页服务（参数同 python -m mcp_service）")
        print("  doctor       检查运行环境、依赖、目录软链接与端口状态")
        print("  smoke        使用官方 MCP 客户端对目标地址做协议级端到端自检")
        print("  token        离线创建/列出/撤销 MCP 访问令牌")
        print("  configure    在服务启动前读取或修改监听端口、外部地址等服务设置")
        print("  relink       建立或修复版本目录到数据目录的软链接")
        print("  reset-admin  重置管理员口令并生成新的一次性设置令牌")
        print("  version      打印版本号")
        return 0

    cmd, rest = args[0], args[1:]
    if cmd == "version":
        print(package_version())
        return 0
    if cmd == "start":
        from .__main__ import main as start_main
        return start_main(rest)
    if cmd == "doctor":
        from .doctor import main as doctor_main
        return doctor_main(rest)
    if cmd == "smoke":
        from .smoke import main as smoke_main
        return smoke_main(rest)
    if cmd == "token":
        return _cmd_token(rest)
    if cmd == "relink":
        return _cmd_relink(rest)
    if cmd == "configure":
        return _cmd_configure(rest)
    if cmd == "reset-admin":
        return _cmd_reset_admin(rest)

    print(f"未知命令：{cmd}（运行 --help 查看可用命令）", file=sys.stderr)
    return 64


if __name__ == "__main__":
    raise SystemExit(main())
