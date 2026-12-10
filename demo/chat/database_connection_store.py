"""Strict, account-scoped and atomic persistence for saved database connections."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from uuid import uuid4

FILENAME = "database_connections.json"
MAX_CONFIG_BYTES = 8 * 1024 * 1024
_STORE_LOCK = RLock()

# MaxCompute and DataWorks accept two spellings of the same parameters: the application writes
# host/database/user/password, while older MCP consoles and scripts wrote endpoint/project/
# access_id/access_key. The backend connects with either spelling, but SQL routing, default
# labels and tool summaries only read the generic names, so reads and writes settle on those.
ALIASED_DB_TYPES = {
    "maxcompute": frozenset({"maxcompute", "odps", "mc", "aliyun_odps"}),
    "dataworks": frozenset({"dataworks", "aliyun_dataworks", "data_works"}),
}
CONFIG_FIELD_ALIASES = {"host": "endpoint", "database": "project", "user": "access_id", "password": "access_key"}
# The first MCP console stored its "read results" choice as prefer_tunnel (auto/true/false); the
# application reads use_instance_tunnel, so an explicit legacy choice is carried over.
LEGACY_READER_MODE = "prefer_tunnel"


class DatabaseConnectionStoreError(RuntimeError):
    """An explicit settings failure that never exposes connection credentials."""


def _aliased_family(db_type) -> str | None:
    folded = str(db_type or "").strip().lower()
    return next((family for family, aliases in ALIASED_DB_TYPES.items() if folded in aliases), None)


def canonical_config(db_type, config) -> dict:
    """Return the parameters under the field names the application itself uses.

    Only the names change: values are copied untouched, other keys stay, and an explicitly named
    endpoint/project/access_id/access_key wins over its generic twin, which is the precedence the
    backend applies when it connects. A connection is only rewritten when it is next saved.
    """
    family = _aliased_family(db_type)
    if family is None:
        return config
    merged = dict(config)
    for generic, alias in CONFIG_FIELD_ALIASES.items():
        value = merged.pop(alias, None)
        if value not in (None, ""):
            merged[generic] = value
    if family == "maxcompute":
        legacy_mode = str(merged.pop(LEGACY_READER_MODE, None) or "").strip().lower()
        if merged.get("use_instance_tunnel") in (None, "") and legacy_mode in {"true", "false"}:
            merged["use_instance_tunnel"] = legacy_mode == "true"
    return merged


def _owner(owner: str) -> str:
    if (not isinstance(owner, str) or not owner.strip() or owner != owner.strip() or owner in {".", ".."}
            or any(character in owner for character in ("/", "\\", "\x00"))):
        raise ValueError("数据库配置账户无效。")
    return owner


def _path(root_for_user, owner: str, filename: str) -> Path:
    if filename != FILENAME:
        raise ValueError("此存储只允许数据库连接配置文件。")
    directory = Path(root_for_user(_owner(owner)))
    path = directory / FILENAME
    if directory.is_symlink() or path.is_symlink():
        raise DatabaseConnectionStoreError("数据库配置路径不能为符号链接。")
    return path


def _store(data) -> dict:
    if not isinstance(data, dict):
        raise DatabaseConnectionStoreError("数据库连接配置格式损坏，请恢复有效备份后重试。")
    connections = data.get("connections", [])
    if not isinstance(connections, list):
        raise DatabaseConnectionStoreError("数据库连接列表格式损坏，请恢复有效备份后重试。")
    for item in connections:
        if (not isinstance(item, dict) or not isinstance(item.get("config"), dict)
                or ("id" in item and not isinstance(item["id"], str))):
            raise DatabaseConnectionStoreError("数据库连接条目格式损坏，请恢复有效备份后重试。")
    ids = tuple(item["id"] for item in connections if item.get("id"))
    if len(ids) != len(set(ids)):
        raise DatabaseConnectionStoreError("数据库连接标识重复，请恢复有效备份后重试。")
    normalized = [
        {**item, "config": canonical_config(item.get("dbType") or item.get("db_type"), item["config"])}
        for item in connections
    ]
    return deepcopy({**data, "connections": normalized})


def _reject_constant(_value):
    raise ValueError("Non-finite JSON number")


def read_config(root_for_user, owner: str, filename: str = FILENAME, default=None) -> dict:
    with _STORE_LOCK:
        path = _path(root_for_user, owner, filename)
        if not path.exists():
            return _store(default if default is not None else {"connections": []})
        try:
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
                if os.fstat(handle.fileno()).st_size > MAX_CONFIG_BYTES:
                    raise DatabaseConnectionStoreError("数据库配置超过读取限额。")
                data = json.load(handle, parse_constant=_reject_constant)
        except (OSError, ValueError, UnicodeError) as error:
            raise DatabaseConnectionStoreError("数据库配置读取失败，请修复文件或恢复有效备份；未覆盖原配置。") from error
        return _store(data)


def _serialized(data) -> str:
    try:
        payload = json.dumps(_store(data), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    except (ValueError, TypeError) as error:
        raise DatabaseConnectionStoreError("数据库配置包含无法保存的字段。") from error
    if len(payload.encode("utf-8")) > MAX_CONFIG_BYTES:
        raise DatabaseConnectionStoreError("数据库配置超过保存限额。")
    return payload


def write_config(root_for_user, owner: str, filename: str, data) -> str:
    with _STORE_LOCK:
        path = _path(root_for_user, owner, filename)
        payload = _serialized(data)
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=".database-connections-", suffix=".tmp", delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            _path(root_for_user, owner, filename)
            os.replace(temporary, path)
        except OSError as error:
            raise DatabaseConnectionStoreError("数据库配置保存失败；原配置已保留，请检查磁盘与权限。") from error
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
        return str(path)


def _connection(connection) -> dict:
    if not isinstance(connection, dict) or not isinstance(connection.get("config"), dict):
        raise ValueError("数据库连接必须包含有效的 config 对象。")
    identifier = connection.get("id")
    if identifier is not None and (not isinstance(identifier, str) or not identifier.strip()):
        raise ValueError("数据库连接标识无效。")
    return deepcopy({
        **connection,
        "id": identifier if identifier is not None else "db_" + uuid4().hex,
        "config": canonical_config(connection.get("dbType") or connection.get("db_type"), connection["config"]),
    })


def update_connection(owner: str, connection, load_config, save_config) -> dict:
    owner = _owner(owner)
    normalized = _connection(connection)
    with _STORE_LOCK:
        previous = _store(load_config(owner, FILENAME, {"connections": []}))
        found = any(item.get("id") == normalized["id"] for item in previous["connections"])
        connections = [normalized if item.get("id") == normalized["id"] else item
                       for item in previous["connections"]]
        updated = {**previous, "connections": connections if found else [*connections, normalized]}
        path = save_config(owner, FILENAME, updated)
        return {"connection": deepcopy(normalized), "path": str(path)}


def delete_connection(owner: str, connection_id: str, load_config, save_config) -> dict:
    owner = _owner(owner)
    if not isinstance(connection_id, str) or not connection_id.strip():
        raise ValueError("数据库连接标识无效。")
    with _STORE_LOCK:
        previous = _store(load_config(owner, FILENAME, {"connections": []}))
        remaining = [item for item in previous["connections"] if item.get("id") != connection_id]
        if len(remaining) == len(previous["connections"]):
            return {"deleted": False, "path": ""}
        path = save_config(owner, FILENAME, {**previous, "connections": remaining})
        return {"deleted": True, "path": str(path)}
