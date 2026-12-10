"""运行中的服务对象：配置、令牌、管理员认证，以及按需加载的智能体桥接与分析运行管理。"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Mapping

from .admin_auth import AdminAuth
from .settings import ENV_DATA_DIR, ServiceSettings, SettingsStore, resolve_app_dir
from .tokens import TokenStore


class Services:
    """One instance per process; tools and admin endpoints close over it."""

    def __init__(self, settings_store: SettingsStore, *, app_dir: str, environ: Mapping[str, str] | None = None):
        self.settings_store = settings_store
        self.app_dir = app_dir
        self.environ = dict(os.environ if environ is None else environ)
        self.started_at = time.time()
        self.tokens = TokenStore(self.service_dir / "tokens.json")
        self.admin = AdminAuth(self.service_dir)
        # 智能体桥接需要导入应用后端（较重且有初始化副作用），在服务启动流程中显式加载。
        self.agent: Any = None
        self.runs: Any = None

    @classmethod
    def create(cls, *, data_dir: str | None = None, app_dir: str | None = None,
               environ: Mapping[str, str] | None = None) -> "Services":
        environ = dict(os.environ if environ is None else environ)
        resolved = data_dir or environ.get(ENV_DATA_DIR, "")
        if not resolved:
            raise ValueError("未指定数据目录：请设置 DEEPANALYZE_MCP_DATA_DIR 或传入 --data-dir。")
        store = SettingsStore(resolved, environ)
        store.initialize()
        return cls(store, app_dir=app_dir or resolve_app_dir(environ), environ=environ)

    @property
    def settings(self) -> ServiceSettings:
        """Settings the service was started with."""
        running = self.settings_store.running()
        if running is None:  # pragma: no cover - create() always initializes first
            raise RuntimeError("服务尚未初始化。")
        return running

    @property
    def data_dir(self) -> Path:
        return Path(self.settings.data_dir)

    @property
    def service_dir(self) -> Path:
        return Path(self.settings_store.data_dir) / "service"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def web_dir(self) -> Path:
        """Static build of the management page, next to this package."""
        return Path(os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web")))
