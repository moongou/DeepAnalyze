"""MCP 服务的配置单一来源。

引导项（数据目录）只来自进程环境或命令行；其余设置保存在数据目录内的
``service/settings.json``，可由管理页修改。显式设置的同名环境变量优先，
供容器或脚本化部署覆盖，被环境变量接管的项在管理页中只读。
"""
from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Mapping

from .jsonstore import StateFileError, read_state, write_json_atomic

ENV_PREFIX = "DEEPANALYZE_MCP_"
ENV_DATA_DIR = ENV_PREFIX + "DATA_DIR"
ENV_APP_DIR = ENV_PREFIX + "APP_DIR"
# 镜像里置为 1：管理页据此说明“监听地址与端口由容器决定”，并提示对外端口由 docker -p 映射。
ENV_CONTAINER = ENV_PREFIX + "CONTAINER"

DEFAULT_PORT = 8300
DEFAULT_OWNER = "mcp"
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_OWNER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_PORT_RANGE = range(1, 65536)

# 可由管理页修改的项，以及修改后必须重启才生效的项。
EDITABLE_KEYS = (
    "host", "port", "admin_port", "public_base_url", "owner",
    "max_concurrent_runs", "run_timeout_minutes", "log_level",
)
RESTART_KEYS = frozenset({"host", "port", "admin_port", "owner", "log_level"})
ENV_OVERRIDES = {
    "host": ENV_PREFIX + "HOST",
    "port": ENV_PREFIX + "PORT",
    "admin_port": ENV_PREFIX + "ADMIN_PORT",
    "public_base_url": ENV_PREFIX + "PUBLIC_BASE_URL",
    "owner": ENV_PREFIX + "OWNER",
    "max_concurrent_runs": ENV_PREFIX + "MAX_CONCURRENT_RUNS",
    "run_timeout_minutes": ENV_PREFIX + "RUN_TIMEOUT_MINUTES",
    "log_level": ENV_PREFIX + "LOG_LEVEL",
}
_LOCK = threading.RLock()


class SettingsError(ValueError):
    """配置值无效；消息直接展示给管理页。"""


@dataclass(frozen=True)
class ServiceSettings:
    data_dir: str
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT
    admin_port: int | None = None
    public_base_url: str = ""
    owner: str = DEFAULT_OWNER
    max_concurrent_runs: int = 2
    run_timeout_minutes: int = 240
    log_level: str = "INFO"

    @property
    def service_dir(self) -> Path:
        return Path(self.data_dir) / "service"

    @property
    def runs_dir(self) -> Path:
        return self.service_dir / "runs"

    @property
    def logs_dir(self) -> Path:
        return Path(self.data_dir) / "logs"

    @property
    def workspace_dir(self) -> Path:
        return Path(self.data_dir) / "workspace"


def _as_int(value: Any, label: str) -> int:
    # 环境变量和命令行参数都是字符串，先按整数字面量转换。
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
        raise SettingsError(f"{label}必须是整数。")
    return int(value)


def validate_value(key: str, value: Any) -> Any:
    """Normalize one editable value or raise SettingsError."""
    if key == "host":
        host = str(value if value is not None else "").strip()
        bracketed = host.startswith("[")
        if (not host or any(character.isspace() for character in host) or "/" in host
                or bracketed != host.endswith("]")):
            raise SettingsError("监听地址无效。")
        return host

    if key in ("port", "admin_port"):
        if value is None or value == "":
            if key == "port":
                raise SettingsError("端口不能为空。")
            return None
        port = _as_int(value, "端口")
        if port not in _PORT_RANGE:
            raise SettingsError("端口必须在 1–65535 之间。")
        return port

    if key == "public_base_url":
        url = str(value or "").strip().rstrip("/")
        if url and not re.fullmatch(r"https?://[^/?#\s]+(/[^?#\s]*)?", url):
            raise SettingsError("外部访问地址必须是不带查询串的完整 http(s) 地址。")
        return url

    if key == "owner":
        owner = str(value or "").strip()
        if not _OWNER_PATTERN.fullmatch(owner):
            raise SettingsError("账户名只能使用字母、数字、点、下划线和连字符，且以字母或数字开头。")
        return owner

    if key == "max_concurrent_runs":
        number = _as_int(value, "并发数")
        if not 1 <= number <= 16:
            raise SettingsError("并发分析数的取值范围：1–16。")
        return number

    if key == "run_timeout_minutes":
        number = _as_int(value, "超时时间")
        if not 0 <= number <= 10080:
            raise SettingsError("单次分析超时的取值范围：0–10080 分钟（0 表示不限制）。")
        return number

    if key == "log_level":
        level = str(value or "").strip().upper()
        if level not in LOG_LEVELS:
            raise SettingsError("日志级别无效。")
        return level

    raise SettingsError("未知的配置项。")


def _validate_together(values: Mapping[str, Any]) -> None:
    admin_port = values.get("admin_port")
    if admin_port is not None and admin_port == values.get("port", DEFAULT_PORT):
        raise SettingsError("管理页端口不能与 MCP 端口相同。")


def default_app_dir() -> str:
    """``demo/chat`` next to this package: the installed release, a staged tree or the checkout."""
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "demo", "chat"))


def resolve_app_dir(environ: Mapping[str, str] | None = None) -> str:
    environ = os.environ if environ is None else environ
    return os.path.abspath(environ.get(ENV_APP_DIR) or default_app_dir())


class SettingsStore:
    """Loads, keeps and updates the effective settings of one running service."""

    def __init__(self, data_dir: str, environ: Mapping[str, str] | None = None):
        self.data_dir = os.path.abspath(data_dir)
        self.environ = dict(os.environ if environ is None else environ)
        self._running: ServiceSettings | None = None

    @property
    def path(self) -> Path:
        return Path(self.data_dir) / "service" / "settings.json"

    def env_locked(self) -> tuple[str, ...]:
        return tuple(key for key in EDITABLE_KEYS if self.environ.get(ENV_OVERRIDES[key], "").strip())

    def container_mode(self) -> bool:
        """Whether the service runs from the container image (the image sets ENV_CONTAINER=1)."""
        return self.environ.get(ENV_CONTAINER, "").strip() == "1"

    def _file_values(self) -> dict[str, Any]:
        payload = read_state(self.path, label="服务设置")
        if payload is None:
            return {}
        if not isinstance(payload, dict):
            raise StateFileError("服务设置格式损坏，请修复文件或从备份恢复；未覆盖原文件。")
        unknown = set(payload) - set(EDITABLE_KEYS)
        if unknown:
            raise StateFileError(f"服务设置包含无法识别的项：{', '.join(sorted(unknown))}。")
        return payload

    def load(self) -> ServiceSettings:
        """Compose defaults < settings.json < environment, validating every value."""
        with _LOCK:
            stored = self._file_values()
            values = {key: validate_value(key, stored[key]) for key in stored}
            for key in self.env_locked():
                values[key] = validate_value(key, self.environ[ENV_OVERRIDES[key]])
            _validate_together(values)
            return ServiceSettings(data_dir=self.data_dir, **values)

    def initialize(self) -> ServiceSettings:
        """Create the service directories and the settings file when missing."""
        with _LOCK:
            settings = self.load()
            for directory in (settings.service_dir, settings.runs_dir, settings.logs_dir):
                directory.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                write_json_atomic(self.path, {
                    key: getattr(settings, key) for key in EDITABLE_KEYS if key not in self.env_locked()
                })
            self._running = settings
            return settings

    def running(self) -> ServiceSettings | None:
        """Settings the service was started with; None before initialize()."""
        with _LOCK:
            return self._running

    def update(self, changes: Mapping[str, Any]) -> tuple[ServiceSettings, tuple[str, ...]]:
        """Validate and persist edits; returns the new effective settings and the changed keys."""
        with _LOCK:
            unknown = set(changes) - set(EDITABLE_KEYS)
            if unknown:
                raise SettingsError(f"未知的配置项：{', '.join(sorted(unknown))}")
            locked = [key for key in changes if key in self.env_locked()]
            if locked:
                names = ", ".join(ENV_OVERRIDES[key] for key in locked)
                raise SettingsError(f"以下设置已由环境变量接管，请修改环境变量：{names}")

            current = self.load()
            merged = {key: getattr(current, key) for key in EDITABLE_KEYS}
            merged.update({key: changes[key] for key in changes})
            normalized = {key: validate_value(key, merged[key]) for key in merged}
            _validate_together(normalized)

            # 环境变量接管的项保持文件原值，避免环境变量撤掉后出现未经确认的跳变。
            persisted = {**self._file_values(), **{key: normalized[key] for key in changes}}
            write_json_atomic(self.path, persisted)

            effective = ServiceSettings(data_dir=self.data_dir, **normalized)
            changed = tuple(key for key in changes if getattr(effective, key) != getattr(current, key))
            return effective, changed

    def restart_pending(self) -> tuple[str, ...]:
        """Restart-dependent keys whose saved value differs from the running one."""
        running = self.running()
        if running is None:
            return ()
        effective = self.load()
        return tuple(
            key for key in EDITABLE_KEYS
            if key in RESTART_KEYS and getattr(effective, key) != getattr(running, key)
        )

    def public_state(self) -> dict[str, Any]:
        running = self.running()
        effective = self.load()
        return {
            "values": {key: getattr(effective, key) for key in EDITABLE_KEYS},
            "env_locked": list(self.env_locked()),
            "env_names": {key: ENV_OVERRIDES[key] for key in self.env_locked()},
            "container": self.container_mode(),
            "restart_pending": list(self.restart_pending()),
            "running": {key: getattr(running, key) for key in EDITABLE_KEYS} if running else None,
            "data_dir": self.data_dir,
            "paths": {
                "settings": str(self.path),
                "service": str(effective.service_dir),
                "runs": str(effective.runs_dir),
                "logs": str(effective.logs_dir),
                "workspace": str(effective.workspace_dir),
            },
        }


def external_base_url(headers: Mapping[str, str], settings: ServiceSettings) -> str:
    """Base URL a client should use, honoring reverse-proxy headers when nothing is configured.

    Only used for display (the connection card in the management page). Nothing that
    the service returns to MCP clients depends on it.
    """
    if settings.public_base_url:
        return settings.public_base_url

    def header(name: str) -> str:
        for key, value in headers.items():
            if key.lower() == name:
                return str(value).split(",")[0].strip()
        return ""

    host = header("x-forwarded-host") or header("host")
    if not host:
        return ""
    forwarded = header("x-forwarded-proto").lower()
    scheme = forwarded if forwarded in ("http", "https") else ("https" if header("x-forwarded-ssl") == "on" else "http")
    prefix = header("x-forwarded-prefix").strip("/")
    return f"{scheme}://{host}{'' if not prefix else '/' + prefix}"


def describe_settings(settings: ServiceSettings) -> dict[str, Any]:
    return {field.name: getattr(settings, field.name) for field in fields(ServiceSettings)}


__all__ = [
    "DEFAULT_OWNER", "DEFAULT_PORT", "EDITABLE_KEYS", "ENV_APP_DIR", "ENV_CONTAINER", "ENV_DATA_DIR", "ENV_OVERRIDES",
    "RESTART_KEYS", "ServiceSettings", "SettingsError", "SettingsStore", "default_app_dir",
    "describe_settings", "external_base_url", "resolve_app_dir", "validate_value",
]
