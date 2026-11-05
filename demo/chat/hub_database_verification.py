"""Bounded, staged Hub database diagnostics with safe evidence and no row values."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import time

from hub_database import DatabaseAccess, SUPPORTED_TYPES, _candidates, _hub, _metadata, _resource_id, _safe_trace
from hub_database_schema import verification_metadata, verification_query

STEP_TIMEOUT_SECONDS = 15
TOTAL_TIMEOUT_SECONDS = 60
STAGES = ("route", "connection", "metadata", "query")
_LABELS = {"route": "项目路由与资源资格", "connection": "数据库连通性", "metadata": "表目录与字段读取", "query": "受限业务取数"}
_REPAIRS = {
    "route": "请在 Hub 检查本项目 db.sql / analysis 绑定、资源健康及访问权限。",
    "connection": "请在 Hub 检查数据库服务、网络与认证凭据，并重新运行资源健康检测。",
    "metadata": "连接已经通过；请检查数据库账户的表目录与字段元数据读取权限。",
    "query": "连接与结构已经通过；请检查数据库账户对业务表的只读查询权限。",
}


class VerificationTimeout(TimeoutError):
    """The diagnostic's total deadline has been reached."""


class DiagnosticFailure(RuntimeError):
    def __init__(self, code, message, repair_hint):
        super().__init__(message)
        self.code, self.repair_hint = code, repair_hint


@dataclass(frozen=True)
class DeadlineHub:
    deadline: float

    def _client(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise VerificationTimeout()
        return _hub(timeout=min(STEP_TIMEOUT_SECONDS, remaining))

    @property
    def config(self):
        return self._client().config

    def _call(self, name, *args, **kwargs):
        result = getattr(self._client(), name)(*args, **kwargs)
        if time.monotonic() > self.deadline:
            raise VerificationTimeout()
        return result

    def resolve(self, *args, **kwargs):
        return self._call("resolve", *args, **kwargs)

    def _request(self, *args, **kwargs):
        return self._call("_request", *args, **kwargs)

    def invoke(self, *args, **kwargs):
        return self._call("invoke", *args, **kwargs)


def _route(hub, resource_id):
    candidate = next((item for item in _candidates(hub, diagnostic=True)
                      if item.get("resource_id") == resource_id), None)
    if candidate is None:
        raise DiagnosticFailure("unbound_resource", "此数据库没有绑定到当前项目的 analysis 任务。", _REPAIRS["route"])
    metadata = _metadata(hub, candidate)
    if metadata["db_type"] not in SUPPORTED_TYPES:
        return {**metadata, "_check": {"status": "failed", "code": "unsupported_driver",
                                       "message": metadata["reason"], "repair_hint": metadata["repair_hint"]}}
    if not metadata["eligible"]:
        return {**metadata, "_check": {"status": "failed", "code": "ineligible_resource",
                                       "message": metadata["reason"], "repair_hint": metadata["repair_hint"]}}
    target = DatabaseAccess(hub, resource_id, metadata["db_type"], metadata["resource_name"], metadata["database"], "test")
    return {**metadata, "target": target, "_check": {"message": "资源已绑定到当前项目，Hub 路由资格通过。"}}


def _connection(target):
    result = target.query("SELECT 1 AS hub_connection_ok", 1)
    probe = result["rows"][0].get("hub_connection_ok") if len(result["rows"]) == 1 else None
    if isinstance(probe, bool) or probe != 1:
        raise DiagnosticFailure("invalid_connection_response", "数据库连通探测未返回预期确认值。", _REPAIRS["connection"])
    return {"trace_id": result.get("trace_id"), "_check": {"message": "数据库连接及只读 SELECT 1 探测通过。"}}


def _metadata_probe(target):
    metadata = verification_metadata(target)
    count, scanned = metadata["table_count"], metadata["scanned_table_count"]
    message = f"可见业务表 {count} 张；本次仅读取一页目录（{scanned} 张），抽查首表最多 50 个字段。"
    return {**metadata, "_check": {"message": message}}


def _query_probe(target, metadata):
    if not metadata["table"]:
        return {"_check": {"status": "partial", "code": "no_tables", "message": "连接与元数据可读，但当前没有业务表，无法验证取数。",
                           "repair_hint": "请在 Hub 选择包含业务表且已授权读取的数据库后重试。"}}
    result = verification_query(target, metadata)
    if not result["rows"]:
        return {"trace_id": result.get("trace_id"), "_check": {"status": "partial", "code": "empty_result",
                "message": "受限表查询执行成功，但抽查表为空，尚无非空取数证据。", "repair_hint": "请确认数据库中已有业务数据，再重新验证。"}}
    expected = metadata["columns"][0]["name"]
    if not result["columns_complete"] or expected not in result["rows"][0]:
        raise DiagnosticFailure("incomplete_query_response", "业务查询响应字段不完整，未确认取数成功。", _REPAIRS["query"])
    return {"trace_id": result.get("trace_id"), "_check": {"message": "已从实际验证的业务表受限读取 1 行；仅记录行数，不保存样本值。", "row_count": 1}}


def _is_timeout(error):
    for _index in range(5):
        if isinstance(error, TimeoutError):
            return True
        reason = getattr(error, "reason", None)
        error = reason if isinstance(reason, BaseException) else getattr(error, "__cause__", None)
        if error is None:
            return False
    return False


def _phase(stage, operation, resource_id):
    started = time.monotonic()
    try:
        value = operation()
        check = {"stage": stage, "status": "passed", "message": _LABELS[stage] + "通过。", "repair_hint": "",
                 **value.get("_check", {})}
        trace = _safe_trace(value.get("trace_id"))
        if trace:
            check = {**check, "trace_id": trace}
    except Exception as error:
        timeout = _is_timeout(error)
        code = "timeout" if timeout else error.code if isinstance(error, DiagnosticFailure) else stage + "_failed"
        message = "验证等待超时，后续步骤已停止。" if timeout else str(error) if isinstance(error, DiagnosticFailure) else _LABELS[stage] + "未通过。"
        repair = error.repair_hint if isinstance(error, DiagnosticFailure) else _REPAIRS[stage]
        value, check = {}, {"stage": stage, "status": "failed", "message": message, "repair_hint": repair, "code": code}
    return {**check, "resource_id": resource_id, "latency_ms": max(0, int((time.monotonic() - started) * 1000))}, value


def _utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _stage_target(target, deadline):
    return replace(target, hub=DeadlineHub(min(deadline, time.monotonic() + STEP_TIMEOUT_SECONDS)))


def _record(resource_id, started_at, started, results):
    checks = tuple(check for check, _value in results)
    values = {stage: value for stage, (_check, value) in zip(STAGES, results)}
    status = "failed" if any(check["status"] == "failed" for check in checks) else "partial" if any(check["status"] == "partial" for check in checks) else "passed"
    issue = next((check for check in checks if check["status"] in {"failed", "partial"}), None)
    route, metadata = values["route"], values["metadata"]
    traces = tuple(check["trace_id"] for check in checks if check.get("trace_id"))
    return {"capability": "db.sql", "task": "analysis", "resource_id": resource_id,
            "resource_name": route.get("resource_name", ""), "db_type": route.get("db_type", ""),
            "configuration_identity": route.get("configuration_identity", ""), "status": status,
            "started_at": started_at, "tested_at": _utc_now(), "latency_ms": max(0, int((time.monotonic() - started) * 1000)),
            "trace_id": traces[-1] if traces else "", "checks": list(checks),
            "message": issue["message"] if issue else "路由、连接、结构与受限业务取数均验证通过。",
            "suggestion": issue.get("repair_hint", "") if issue else "可以保存此连接并在分析中选择。",
            "query_ok": checks[-1]["status"] == "passed", "metadata_readable": checks[2]["status"] == "passed",
            **{key: metadata[key] for key in ("table_count", "scanned_table_count") if key in metadata}}


def verify_connection(resource_id: str) -> dict:
    resource_id = _resource_id({"connection_mode": "hub", "hub_resource_id": resource_id})
    started_at, started = _utc_now(), time.monotonic()
    deadline = started + TOTAL_TIMEOUT_SECONDS
    hub = DeadlineHub(min(deadline, started + STEP_TIMEOUT_SECONDS))
    route = _phase("route", lambda: _route(hub, resource_id), resource_id)
    results = (route,)
    for stage in STAGES[1:]:
        if results[-1][0]["status"] == "failed" or results[-1][0]["status"] == "skipped":
            outcome = ({"stage": stage, "status": "skipped", "message": "前序步骤未通过，未执行此步骤。",
                        "repair_hint": "请先修复前序失败项后重新验证。", "latency_ms": 0, "resource_id": resource_id}, {})
        else:
            target = _stage_target(route[1]["target"], deadline)
            operation = (lambda: _connection(target)) if stage == "connection" else (lambda: _metadata_probe(target)) if stage == "metadata" else (lambda: _query_probe(target, results[2][1]))
            outcome = _phase(stage, operation, resource_id)
        results = (*results, outcome)
    record = _record(resource_id, started_at, started, results)
    return {"success": record["status"] == "passed", "verification": record}
