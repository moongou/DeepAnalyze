"""导入应用后端前的环境准备，以及导入后的数据目录一致性校验。

后端在导入时就读取环境变量并初始化一部分 Web 应用，所以环境必须在任何
``backend`` 代码执行之前设置好；导入后再核对它的数据路径确实落在数据目录内。
"""
from __future__ import annotations

import importlib
import logging
import os
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Mapping

from .layout import LayoutError
from .services import Services

LOG = logging.getLogger(__name__)

# MCP 服务的结构性设置，总是覆盖外部取值。模型接口相关的 DEEPANALYZE_DEFAULT_MODEL_*
# 不在此列，由管理页写入的模型配置决定。
BACKEND_ENV = {
    # 报告文件由 MCP 服务在同一端口提供，不再启动后端自带的文件服务端口。
    "DEEPANALYZE_DISABLE_FILE_SERVER": "1",
    # 报告内的文件链接使用相对路径 /workspace-files/...，不含主机和端口。
    "DEEPANALYZE_RELATIVE_FILE_URLS": "1",
    # 只使用远端模型接口，不探测本机模型。
    "DEEPANALYZE_COMPUTE_BACKEND": "cpu",
    # 离线环境：任何组件都不得尝试联网安装或下载。
    "PIP_NO_INDEX": "1",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "MPLBACKEND": "Agg",
}


def compat_library_dir() -> str | None:
    """Directory of the system runtime libraries shipped beside the interpreter (libgomp).

    It exists only in an installed release; a source checkout has none.
    """
    compat = Path(__file__).resolve().parent.parent / "runtime" / "lib" / "compat"
    return str(compat) if compat.is_dir() else None


def library_path(environ: Mapping[str, str]) -> str | None:
    """LD_LIBRARY_PATH that makes the shipped libraries visible, or None when nothing needs changing."""
    compat = compat_library_dir()
    existing = environ.get("LD_LIBRARY_PATH", "")
    if compat is None or compat in existing.split(os.pathsep):
        return None
    return compat + (os.pathsep + existing if existing else "")


def ensure_runtime_libraries() -> None:
    """Make the shipped libraries visible to this process, whatever way it was started.

    The dynamic loader reads LD_LIBRARY_PATH only when a process starts, so a service
    started without the launcher (a plain ``python -m mcp_service``) would miss libgomp.
    Replacing the process image keeps the PID, so systemd and the launcher see no change.
    """
    env = dict(os.environ)
    value = library_path(env)
    if value is None:
        return
    env["LD_LIBRARY_PATH"] = value
    os.execve(sys.executable, sys.orig_argv, env)


def backend_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """Environment for the current process and for analysis worker subprocesses."""
    prepared = dict(environ)
    prepared.update(BACKEND_ENV)
    # 缓存类目录放进数据目录，代码目录保持只读。
    data_dir = environ.get("DEEPANALYZE_MCP_DATA_DIR", "")
    if data_dir:
        cache = Path(data_dir) / "service" / "cache"
        prepared.setdefault("MPLCONFIGDIR", str(cache / "matplotlib"))
    return prepared


def import_backend(app_dir: str) -> ModuleType:
    """Import ``backend`` the way the existing deployments do: from its own directory."""
    app_dir = os.path.abspath(app_dir)
    if not os.path.isfile(os.path.join(app_dir, "backend.py")):
        raise LayoutError(f"应用目录下找不到 backend.py：{app_dir}")
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)
    # 与现有 systemd 单元的 WorkingDirectory 一致：字体等资源的回退查找以当前目录为起点。
    os.chdir(app_dir)
    started = time.monotonic()
    module = importlib.import_module("backend")
    LOG.info("应用后端加载完成（%.1f 秒）", time.monotonic() - started)
    return module


def verify_data_layout(backend: ModuleType, settings) -> None:
    """Refuse to run unless every backend data location resolves into the data directory."""
    data_dir = Path(settings.data_dir).resolve()
    expected = {
        "CONFIG_BASE_DIR": data_dir / "configs",
        "WORKSPACE_BASE_DIR": data_dir / "workspace",
        "PROJECTS_BASE_DIR": data_dir / "projects",
        "DB_PATH": data_dir / "deepanalyze.db",
    }
    problems = []
    for name, target in expected.items():
        actual = Path(getattr(backend, name)).resolve()
        if actual != target:
            problems.append(f"{name} = {actual}（应为 {target}）")
    if problems:
        raise LayoutError("应用的数据路径没有落在数据目录内，已停止启动：\n  " + "\n  ".join(problems))


def load_agent(services: Services) -> None:
    """Import the backend in-process and attach the agent bridge to ``services``."""
    from .agent_bridge import AgentBridge

    services.backend_environ = backend_environment(services.environ)
    os.environ.update(services.backend_environ)
    backend = import_backend(services.app_dir)
    verify_data_layout(backend, services.settings)
    services.agent = AgentBridge(backend, services)
