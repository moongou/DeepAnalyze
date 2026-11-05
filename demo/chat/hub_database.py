"""Project-scoped, read-only database access through Agent Resource Hub."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Callable, Optional
from urllib.parse import quote

ROW_LIMIT = 50
MAX_SQL_CHARS = 65_536
SUPPORTED_TYPES = frozenset({"sqlite", "postgresql", "mysql"})
_PROVIDERS = {"postgres": "postgresql", "postgresql": "postgresql", "mysql": "mysql", "sqlite": "sqlite"}
_RESOURCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$")
_BLOCKED_SQL = re.compile(
    r"\b(insert|update|delete|merge|replace|drop|alter|create|truncate|grant|revoke|copy|call|"
    r"execute|attach|detach|vacuum|pragma|into|load_extension|writefile|pg_read_file|dblink)\b", re.I,
)


class HubDatabaseError(RuntimeError):
    """A safe error suitable for the account's settings and analysis output."""


def is_hub_database(config) -> bool:
    return isinstance(config, dict) and config.get("connection_mode") == "hub"


def _hub(timeout=120):
    from hub_resources import get_hub
    return get_hub(timeout=timeout)


def _resource_id(config: dict) -> str:
    if not is_hub_database(config):
        raise ValueError("请选择 Hub 数据库连接。")
    resource_id = config.get("hub_resource_id")
    if not isinstance(resource_id, str) or not _RESOURCE_ID.fullmatch(resource_id):
        raise ValueError("Hub 数据库资源标识无效，请重新选择。")
    if config.get("hub_task", "analysis") != "analysis":
        raise ValueError("数据库连接只允许当前项目的 analysis 任务路由。")
    return resource_id


def _candidates(hub, diagnostic=False) -> tuple:
    try:
        plan = hub.resolve("db.sql", task="analysis")
    except Exception:
        if not diagnostic:
            raise
        return _bound_candidates(hub)
    candidates = plan.get("candidates", ()) if isinstance(plan, dict) else ()
    if not isinstance(candidates, (tuple, list)):
        raise HubDatabaseError("Hub 数据库目录响应无效，请在 Hub 检查项目路由。")
    trace = _safe_trace(plan.get("trace_id"))
    revision = _route_revision(plan.get("configuration_fingerprint"))
    return tuple({**item, "route_trace_id": trace, "route_configuration_fingerprint": revision}
                 for item in candidates if isinstance(item, dict))


def _bound_candidates(hub) -> tuple:
    """Retain unhealthy bindings when resolve cannot produce an executable plan."""
    agent_id = str(hub.config.get("agent", {}).get("id") or "")
    if not _RESOURCE_ID.fullmatch(agent_id):
        raise HubDatabaseError("Hub 项目标识无效。")
    rows = hub._request("GET", "/agents/" + quote(agent_id, safe="") + "/bindings")
    if not isinstance(rows, list):
        raise HubDatabaseError("Hub 项目绑定目录响应无效。")
    bindings = tuple(item for item in rows if isinstance(item, dict) and item.get("capability") == "db.sql")
    exact = tuple(item for item in bindings if (item.get("conditions") or {}).get("task") == "analysis")
    selected = exact or tuple(item for item in bindings if not (item.get("conditions") or {}).get("task"))
    return tuple({**item, "eligible": False, "route_configuration_fingerprint": "",
                  "reason": "disabled" if item.get("enabled") is False
                  else "route_unavailable"} for item in selected)


def _safe_trace(value) -> str:
    return value if isinstance(value, str) and _RESOURCE_ID.fullmatch(value) else ""


def _route_revision(value) -> str:
    return value.lower() if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) else ""


def _configuration_identity(detail, candidate, provider, config) -> str:
    revision = _route_revision(candidate.get("route_configuration_fingerprint"))
    if not revision:
        return ""
    identity = {"provider": provider, "config": config, "provider_id": detail.get("provider_id"),
                "credential_id": detail.get("credential_id"), "route_configuration_fingerprint": revision}
    fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return "sha256:" + fingerprint


def _unavailable_reason(candidate: dict) -> tuple:
    reason = str(candidate.get("reason") or "").lower()
    if candidate.get("health") in {"unhealthy", "disabled"} or "unhealthy" in reason:
        return "最近健康检测失败，当前不可执行查询。", "请在 Hub 检查数据库服务与凭据，并重新运行资源健康检测。"
    if "disabled" in reason or "停用" in reason:
        return "项目绑定或数据库资源已停用。", "请在 Hub 启用本项目绑定及数据库资源后重试。"
    if "额度" in reason or "quota" in reason:
        return "数据库资源调用额度不可用。", "请在 Hub 检查调用额度与预算配置。"
    if "熔断" in reason or candidate.get("breaker_open"):
        return "数据库资源正在熔断冷却。", "请修复 Hub 资源故障，等待冷却结束后重试。"
    return "该资源已绑定，但当前 Hub 路由不可用。", "请在 Hub 检查 db.sql / analysis 绑定、资源健康与访问权限。"


def _metadata(hub, candidate: dict) -> dict:
    resource_id = str(candidate.get("resource_id") or "")
    if not _RESOURCE_ID.fullmatch(resource_id):
        raise HubDatabaseError("Hub 数据库资源标识无效。")
    detail = hub._request("GET", "/resources/" + quote(resource_id, safe=""))
    config = detail.get("config", {}) if isinstance(detail, dict) else {}
    provider = detail.get("provider_type", "") if isinstance(detail, dict) else ""
    db_type = _PROVIDERS.get(str(provider).lower(), str(provider).lower())
    states = (candidate.get("health"), detail.get("status"))
    health = next((state for state in states if state in {"disabled", "unhealthy"}),
                  next((state for state in states if state in {"healthy", "degraded", "unknown", "pending"}), "unknown"))
    eligible = (candidate.get("eligible") is True and db_type in SUPPORTED_TYPES
                and health not in {"unhealthy", "disabled"} and detail.get("enabled") is not False)
    reason, repair = ("当前路由可用，尚需验证数据库连接与取数。", "") if eligible else _unavailable_reason({**candidate, "health": health})
    if db_type not in SUPPORTED_TYPES:
        reason, repair = "当前 Hub 数据库驱动尚不支持可靠的结构读取和只读查询。", "请选择 Hub 中的 SQLite、PostgreSQL 或 MySQL 资源。"
    return {"resource_id": resource_id, "resource_name": str(candidate.get("resource_name") or resource_id),
            "db_type": db_type, "database": str(config.get("database") or config.get("project") or ""),
            "eligible": eligible, "health": health, "reason": reason, "repair_hint": repair,
            "configuration_identity": _configuration_identity(detail, candidate, provider, config),
            "trace_id": candidate.get("route_trace_id", "")}


def _catalog_item(hub, candidate):
    try:
        return _metadata(hub, candidate)
    except Exception:
        return {"resource_id": str(candidate.get("resource_id") or ""),
                "resource_name": str(candidate.get("resource_name") or ""), "db_type": "", "database": "",
                "eligible": False, "health": "unknown", "configuration_identity": "",
                "reason": "无法读取此 Hub 数据库的资源详情。", "repair_hint": "请检查 Hub 资源是否仍存在及当前项目的目录访问权限。"}


def catalog() -> dict:
    try:
        hub = _hub(timeout=15)
        candidates = _candidates(hub, diagnostic=True)
        connections = [_catalog_item(hub, item) for item in candidates]
        return {"connections": connections, "route_available": any(item["eligible"] for item in connections),
                "message": "请选择已授权的 Hub 数据库。" if connections else "Hub 尚未给本项目 analysis 任务绑定 db.sql 数据库，请先在 Hub 配置。"}
    except Exception:
        return {"connections": [], "route_available": False,
                "message": "Hub 数据库路由不可用或尚未绑定，请在 Hub 检查本项目的 db.sql / analysis 配置。"}


def validate_readonly_sql(sql: str) -> str:
    if not isinstance(sql, str) or not sql.strip() or len(sql) > MAX_SQL_CHARS:
        raise ValueError("请提供一条有效且不超过 64 KiB 的只读 SQL。")
    statement = sql.strip().removesuffix(";").strip()
    if ";" in statement or "\x00" in statement:
        raise ValueError("Hub 数据库一次仅支持一条只读 SQL。")
    unquoted = re.sub(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|`(?:``|[^`])*`|\[(?:[^\]])*\]", " ", statement)
    unquoted = re.sub(r"/\*.*?\*/|--[^\n]*", " ", unquoted, flags=re.S)
    if not re.match(r"^\s*(select|with)\b", unquoted, re.I) or _BLOCKED_SQL.search(unquoted):
        raise ValueError("Hub 数据库只允许 SELECT / WITH 只读查询。")
    return statement


def _limit(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("查询行数必须为正整数。")
    return min(value, ROW_LIMIT)


def _result(response: dict, maximum: int) -> dict:
    if not isinstance(response, dict) or response.get("success") is not True:
        raise HubDatabaseError("Hub 数据库查询未成功，请检查资源状态和只读查询权限。")
    data = response.get("result")
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise HubDatabaseError("Hub 数据库返回的结果格式无效。")
    columns = data.get("columns") or (list(rows[0]) if rows else [])
    if not isinstance(columns, list) or not all(isinstance(name, str) for name in columns):
        raise HubDatabaseError("Hub 数据库返回的字段格式无效。")
    complete = bool(columns) and all(set(row) == set(columns) for row in rows)
    return {"columns": list(columns), "rows": [dict(row) for row in rows[:maximum]],
            "row_count": min(len(rows), maximum), "truncated": bool(data.get("truncated")) or len(rows) > maximum,
            "max_rows": maximum, "columns_complete": complete, "trace_id": _safe_trace(response.get("trace_id")),
            "value_transport": "hub_json", "native_types_preserved": False,
            "type_warning": "Hub 使用 JSON 传递查询值，数据库原生 Decimal、日期和二进制类型不保证保真；精确金额或长数字代码应在 SQL 中显式转为文本后取数。",
            "warning": "" if complete else "Hub 未提供完整的结果字段信息；此结果不能作为完整字段验收依据。"}


@dataclass(frozen=True)
class DatabaseAccess:
    hub: object
    resource_id: str
    db_type: str
    label: str
    database: str
    purpose: str = "business"

    def query(self, sql: str, max_rows: int = ROW_LIMIT) -> dict:
        maximum = _limit(max_rows)
        statement = validate_readonly_sql(sql)
        try:
            response = self.hub.invoke("db.sql", "query", {"sql": statement}, task="analysis",
                                       purpose=self.purpose, resource_id=self.resource_id)
        except Exception as error:
            raise HubDatabaseError("Hub 数据库查询失败，请检查 Hub 服务、资源授权和只读查询权限。") from error
        if not isinstance(response, dict) or response.get("resource_id") != self.resource_id:
            raise HubDatabaseError("Hub 返回的数据库与已选择资源不一致，已停止读取。")
        return _result(response, maximum)


def access(db_type: str, config: dict, purpose: str = "business") -> DatabaseAccess:
    resource_id = _resource_id(config)
    if purpose not in {"business", "test"}:
        raise ValueError("Hub 调用用途无效。")
    try:
        hub = _hub()
        candidate = next((item for item in _candidates(hub)
                          if item.get("resource_id") == resource_id and item.get("eligible") is True), None)
        if candidate is None:
            raise HubDatabaseError("该数据库未绑定到本项目 analysis 任务，或当前不可用；请在 Hub 检查。")
        metadata = _metadata(hub, candidate)
    except HubDatabaseError:
        raise
    except Exception as error:
        raise HubDatabaseError("无法读取 Hub 数据库授权，请检查本项目的 db.sql / analysis 路由。") from error
    if metadata["db_type"] not in SUPPORTED_TYPES:
        raise HubDatabaseError("当前 Hub 数据库驱动尚不支持可靠的结构读取和只读查询。")
    if not metadata["eligible"]:
        raise HubDatabaseError(metadata["reason"])
    normalized = _PROVIDERS.get(str(db_type).lower(), str(db_type).lower())
    if normalized != metadata["db_type"]:
        raise HubDatabaseError("数据库类型与 Hub 实际资源不一致，请刷新目录后重新选择。")
    return DatabaseAccess(hub, resource_id, normalized, metadata["resource_name"], metadata["database"], purpose)


def query(db_type: str, config: dict, sql: str, max_rows: int = ROW_LIMIT,
          purpose: str = "business", validate_sql: Optional[Callable] = None) -> dict:
    statement = validate_readonly_sql(sql)
    if validate_sql is not None:
        statement = validate_sql(statement)
    return access(db_type, config, purpose).query(statement, max_rows)


def test_connection(db_type: str, config: dict) -> dict:
    from hub_database_schema import connection_probe
    target = access(db_type, config, "test")
    target.query("SELECT 1 AS hub_connection_ok", 1)
    return connection_probe(target)


def snapshot(db_type: str, config: dict) -> dict:
    from hub_database_schema import build_snapshot
    return build_snapshot(access(db_type, config))


def schema_graph(db_type: str, config: dict) -> dict:
    from hub_database_schema import build_graph
    return build_graph(access(db_type, config))


def find_tables(db_type: str, config: dict, query: str = "", known_table_names=()) -> list:
    from hub_database_schema import find_tables as find
    return find(access(db_type, config), query, known_table_names)


def preview_table(db_type: str, config: dict, table_id: str, source_id: str = "") -> dict:
    from hub_database_schema import preview_table as preview
    return preview(access(db_type, config), table_id, source_id)


def explore(db_type: str, config: dict, source_id: str = "", sample_row_limit: int = 10) -> dict:
    from hub_database_schema import explore as explore_target
    return explore_target(access(db_type, config), source_id, sample_row_limit)


def full_sync_tables(db_type: str, config: dict, sample_row_limit: int = 1):
    from hub_database_schema import full_sync_tables as sync
    return sync(access(db_type, config), sample_row_limit)
