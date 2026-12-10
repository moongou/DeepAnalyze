"""``python -m mcp_service``：启动服务。

命令行里给出的监听与运行参数等同于环境变量（优先于数据目录内保存的设置），
因此安装时希望长期生效、并能在管理页修改的取值，应写入 ``service/settings.json``
而不是每次启动都传参。
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sys
from pathlib import Path
from typing import Sequence

import uvicorn

from . import SERVICE_NAME, package_version
from .admin_auth import AdminAuthError
from .app import create_app
from .jsonstore import StateFileError
from .layout import LayoutError, link_problems
from .logging_setup import configure_logging
from .services import Services
from .settings import ENV_OVERRIDES, SettingsError

EXIT_USAGE = 64
EXIT_CONFIG = 78
FLAGS_TO_ENV = {
    "host": "HOST", "port": "PORT", "admin_port": "ADMIN_PORT", "public_base_url": "PUBLIC_BASE_URL",
    "owner": "OWNER", "max_concurrent_runs": "MAX_CONCURRENT_RUNS", "run_timeout_minutes": "RUN_TIMEOUT_MINUTES",
    "log_level": "LOG_LEVEL",
}
LOG = logging.getLogger("mcp_service")


class _Server(uvicorn.Server):
    """uvicorn 默认为每个实例安装自己的信号处理；多监听时改由本模块统一处理。"""

    @contextlib.contextmanager
    def capture_signals(self):
        yield


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m mcp_service",
        description="启动 DeepAnalyze MCP 服务。数据目录由 --data-dir 或 DEEPANALYZE_MCP_DATA_DIR 指定。",
    )
    parser.add_argument("--data-dir", help="数据目录：所有需要保存的内容的唯一根目录")
    parser.add_argument("--app-dir", help="应用目录（包含 backend.py）；缺省为本包旁的 demo/chat")
    parser.add_argument("--host", help="监听地址，默认 0.0.0.0")
    parser.add_argument("--port", type=int, help="监听端口，默认 8300")
    parser.add_argument("--admin-port", type=int, help="可选：把管理页单独放到这个端口，主端口只保留 /mcp")
    parser.add_argument("--public-base-url", help="可选：外部访问本服务使用的根地址（含协议、主机、端口或路径前缀）")
    parser.add_argument("--owner", help="分析所用的账户名，默认 mcp")
    parser.add_argument("--max-concurrent-runs", type=int, help="同时运行的分析数，默认 2")
    parser.add_argument("--run-timeout-minutes", type=int, help="单次分析超时分钟数，0 表示不限制，默认 240")
    parser.add_argument("--log-level", help="DEBUG、INFO、WARNING 或 ERROR")
    parser.add_argument(
        "--without-agent", action="store_true",
        help="不加载应用后端：仅用于诊断，此时无法分析或查询数据",
    )
    return parser


def _environment(args: argparse.Namespace) -> dict[str, str]:
    environ = dict(os.environ)
    if args.data_dir:
        environ["DEEPANALYZE_MCP_DATA_DIR"] = args.data_dir
    for flag, suffix in FLAGS_TO_ENV.items():
        value = getattr(args, flag)
        if value is not None:
            environ[ENV_OVERRIDES[flag]] = str(value)
    return environ


async def _serve(services: Services) -> None:
    settings = services.settings
    listeners = [("all", settings.host, settings.port)]
    if settings.admin_port is not None:
        listeners = [("mcp", settings.host, settings.port), ("admin", settings.host, settings.admin_port)]
    servers = []
    for surface, host, port in listeners:
        config = uvicorn.Config(
            create_app(services, surface=surface), host=host, port=port,
            log_config=None, access_log=False, timeout_graceful_shutdown=30,
        )
        servers.append(_Server(config))
    loop = asyncio.get_running_loop()

    def stop(*_signals) -> None:
        for server in servers:
            server.should_exit = True

    for signum in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(signum, stop)
    await asyncio.gather(*(server.serve() for server in servers))


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    environ = _environment(args)

    from .bootstrap import ensure_runtime_libraries

    # 必须在任何扩展模块被导入之前完成：安装包自带的 libgomp 只在进程启动时被加载器查找。
    ensure_runtime_libraries()

    try:
        services = Services.create(app_dir=args.app_dir, environ=environ)
    except (ValueError, SettingsError, StateFileError) as error:
        print(f"无法启动：{error}", file=sys.stderr)
        return EXIT_USAGE
    settings = services.settings
    configure_logging(settings.log_level, services.logs_dir)
    logging.getLogger("uvicorn.error").setLevel(settings.log_level.upper())
    # 访问日志只在排查问题时需要，避免管理页的常规请求刷屏。
    logging.getLogger("uvicorn.access").setLevel(logging.DEBUG if settings.log_level.upper() == "DEBUG" else logging.WARNING)
    LOG.info("%s %s 启动，数据目录 %s", SERVICE_NAME, package_version(), settings.data_dir)

    # 代码目录必须已按链接约定指向数据目录，否则后端会把数据写回代码目录。
    release_root = Path(services.app_dir).resolve().parent.parent
    problems = link_problems(release_root, Path(settings.data_dir))
    if problems:
        LOG.error("代码目录未链接到数据目录，已停止启动：\n  %s", "\n  ".join(problems))
        return EXIT_CONFIG

    try:
        if not args.without_agent:
            from .bootstrap import load_agent

            load_agent(services)
            from .run_manager import RunManager

            services.runs = RunManager(services)
        setup_token = services.admin.ensure_setup_token()
        if setup_token:
            LOG.warning(
                "尚未设置管理员口令。首次打开管理页时需要一次性设置令牌（仅显示这一次，"
                "也保存在 %s）：%s", services.admin.setup_token_path(), setup_token,
            )
    except (LayoutError, ImportError, StateFileError, AdminAuthError, OSError) as error:
        LOG.error("启动失败：%s", error)
        return EXIT_CONFIG

    try:
        asyncio.run(_serve(services))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
