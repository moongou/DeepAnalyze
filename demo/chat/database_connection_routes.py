"""Authenticated database routing; Hub credentials stay behind the Hub boundary."""
from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from business_knowledge.api_limits import make_rate_limiter

MAX_DATABASE_BODY = 600 * 1024


def database_probe(resource_id):
    from hub_database_verification import verify_connection
    return verify_connection(resource_id)


def _catalog_for_owner(owner, root_for_user):
    result = database_catalog()
    if root_for_user is None:
        return result
    from hub_verification_store import read_verification, VerificationStoreError
    root = root_for_user(owner)
    try:
        connections = [{**item, "last_verification": read_verification(
            root, "db.sql", "analysis", item["resource_id"], item["configuration_identity"])
            if item.get("configuration_identity") else None}
            for item in result["connections"]]
    except VerificationStoreError:
        return {**result, "connections": [{**item, "last_verification": None} for item in result["connections"]],
                "verification_warning": "最近验证记录无法读取，请检查账户存储；当前健康与路由信息仍可查看。"}
    return {**result, "connections": connections}


def run_database_verification(owner, resource_id, root_for_user=None):
    from hub_verification_store import verification_slot, VerificationBusyError, write_verification
    root = root_for_user(owner) if root_for_user is not None else "verification-account-" + owner
    try:
        with verification_slot(root):
            result = database_probe(resource_id)
            if root_for_user is None:
                return result
            try:
                stored = write_verification(root, result["verification"])
                return {**result, "verification": stored}
            except (ValueError, OSError, RuntimeError):
                verification = {**result["verification"], "status": "partial",
                    "message": "连接验证步骤已完成，但结果未能保存。",
                    "suggestion": "请检查账户配置目录的磁盘空间和权限；本次结果不会作为已保存证据。",
                    "checks": [*result["verification"].get("checks", []), {
                        "stage": "persistence", "status": "failed", "message": "验证结果保存失败。"}]}
                raise HTTPException(503, detail={"message": "验证已完成，但结果无法保存；请检查账户配置目录。",
                                               "verification": verification}) from None
    except VerificationBusyError:
        raise HTTPException(409, "当前账户已有模型或数据库验证正在执行，请等待完成后重试。") from None


def database_catalog():
    from hub_database import catalog
    result = catalog()
    return {**result, "connections": result.get("connections", result.get("resources", []))}


def _hub(config):
    return isinstance(config, dict) and config.get("connection_mode") == "hub"


def _connections(owner, load_config):
    saved = load_config(owner, "database_connections.json", {"connections": []})
    return saved.get("connections", []) if isinstance(saved, dict) else []


def _owned_hub(owner, config, load_config):
    resource_id = config.get("hub_resource_id")
    matches = tuple(item for item in _connections(owner, load_config)
                    if _hub(item.get("config"))
                    and item["config"].get("hub_resource_id") == resource_id)
    if len(matches) != 1:
        raise HTTPException(403, "请先在当前账户保存并选择该 Hub 数据库连接。")
    return matches[0]


def resolve_selected_sources(owner, selected, load_config):
    if not isinstance(selected, list) or len(selected) > 20:
        raise HTTPException(422, "数据源选择格式无效或数量过多。")
    saved = {item.get("id"): item for item in _connections(owner, load_config)}
    result = []
    for item in selected:
        if not isinstance(item, dict):
            raise HTTPException(422, "数据源选择格式无效。")
        owned = saved.get(item.get("id"))
        if owned:
            result = [*result, {**owned, "config": {**owned.get("config", {})}}]
        elif _hub(item.get("config")) or str(item.get("id", "")).startswith("hub_db_"):
            raise HTTPException(403, "所选 Hub 数据源不属于当前账户。")
        else:
            result = [*result, {**item}]
    return result


def selected_session_context(cache, owner, session, sources, fingerprint):
    context = cache.get((owner, session), {})
    current_sources = {fingerprint(source) for source in sources}
    if not isinstance(context, dict) or context.get("source_fingerprint") not in current_sources:
        return {}
    return {**context}


def _hub_reference(resource_id):
    match = next((item for item in database_catalog()["connections"]
                  if item.get("resource_id") == resource_id and item.get("eligible")), None)
    if match is None:
        raise HTTPException(403, "该数据库未绑定当前项目、已停用或当前不可用，请刷新 Hub 连接。")
    return {
        "id": "hub_db_" + resource_id,
        "dbType": match["db_type"],
        "label": "Hub · " + str(match.get("resource_name") or resource_id),
        "config": {"connection_mode": "hub", "hub_resource_id": resource_id,
                   "hub_task": "analysis", "database": str(match.get("database") or resource_id)},
    }


class HubDatabaseSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


def create_router(resolve_user, load_config, save_config, root_for_user=None):
    router = APIRouter(prefix="/api/resource-connections/databases", tags=["resource-connections"])
    rate = make_rate_limiter()

    def identity(request: Request):
        owner = resolve_user(request)
        if not owner:
            raise HTTPException(401, "请先登录后管理数据库连接。")
        rate(owner, 60)
        return owner

    @router.get("")
    async def available(request: Request):
        owner = identity(request)
        try:
            return {"success": True, **await asyncio.to_thread(_catalog_for_owner, owner, root_for_user)}
        except Exception:
            raise HTTPException(503, "无法读取 Hub 数据库目录，请检查 Hub 服务与项目绑定。") from None

    @router.post("")
    async def select(body: HubDatabaseSelection, owner: str = Depends(identity)):
        try:
            connection = await asyncio.to_thread(_hub_reference, body.resource_id)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "无法验证 Hub 数据库，请检查 Hub 服务与项目绑定。") from None
        from database_connection_store import update_connection
        await asyncio.to_thread(update_connection, owner, connection, load_config, save_config)
        return {"success": True, "connection": connection, "message": "Hub 数据库引用已保存，可随时更换。"}

    @router.post("/test")
    async def test(body: HubDatabaseSelection, owner: str = Depends(identity)):
        rate("test:" + owner, 4)
        return await asyncio.to_thread(run_database_verification, owner, body.resource_id, root_for_user)

    return router


def _normalize_body(owner, path, body, load_config):
    if not isinstance(body, dict):
        raise HTTPException(422, "数据库请求必须为对象。")
    normalized = {**body, "username": owner}
    config = body.get("config")
    if _hub(config):
        if path.endswith("/test"):
            source = _hub_reference(str(config.get("hub_resource_id") or ""))
        else:
            source = _owned_hub(owner, config, load_config)
        normalized = {**normalized, "db_type": source["dbType"], "config": {**source["config"]}}
    if isinstance(body.get("selected_database_sources"), list):
        normalized = {**normalized, "selected_database_sources": resolve_selected_sources(
            owner, body["selected_database_sources"], load_config)}
    connection = body.get("connection")
    if isinstance(connection, dict) and _hub(connection.get("config")):
        normalized = {**normalized, "connection": _hub_reference(
            str(connection["config"].get("hub_resource_id") or ""))}
    return normalized


class DatabaseConnectionMiddleware:
    """Apply token ownership and quotas to both legacy and same-origin DB routes."""
    def __init__(self, app, resolve_user, load_config):
        self.app, self.resolve_user, self.load_config = app, resolve_user, load_config
        self.rate = make_rate_limiter()

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        selection = any(path == prefix or path.startswith(prefix + "/") for prefix in (
            "/api/resource-connections/databases", "/v1/resource-connections/databases"))
        protected = (selection or path.startswith(("/api/db/", "/v1/database/"))
                     or path in ("/api/config/databases", "/v1/config/databases"))
        if scope["type"] != "http" or not protected:
            return await self.app(scope, receive, send)
        try:
            owner = self.resolve_user(Request(scope))
            if not owner:
                raise HTTPException(401, "请先登录后使用数据库连接。")
            self.rate(owner, 120)
            updated = {**scope, "query_string": urlencode({
                **dict(parse_qsl(scope.get("query_string", b"").decode())), "username": owner}).encode()}
            if scope.get("method") in ("GET", "HEAD", "OPTIONS"):
                return await self.app(updated, receive, send)
            content = await _read_body(receive)
            body = json.loads(content or b"{}")
            if not selection:
                body = await asyncio.to_thread(_normalize_body, owner, path, body, self.load_config)
            encoded = json.dumps(body, ensure_ascii=False).encode()
            headers = tuple((key, value) for key, value in updated.get("headers", ())
                            if key.lower() != b"content-length")
            updated = {**updated, "headers": (*headers, (b"content-length", str(len(encoded)).encode()))}
            delivered = False

            async def replay():
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": encoded, "more_body": False}

            return await self.app(updated, replay, send)
        except HTTPException as error:
            await JSONResponse({"detail": error.detail}, status_code=error.status_code,
                               headers=error.headers)(scope, receive, send)
        except (ValueError, UnicodeError):
            await JSONResponse({"detail": "数据库请求格式无效。"}, status_code=422)(scope, receive, send)
        except RuntimeError:
            await JSONResponse({"detail": "数据库配置或路由不可用，请检查已保存配置与 Hub 服务状态。"},
                               status_code=503)(scope, receive, send)


async def _read_body(receive):
    body = b""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise HTTPException(400, "数据库请求已断开。")
        body = body + message.get("body", b"")
        if len(body) > MAX_DATABASE_BODY:
            raise HTTPException(413, "数据库请求超过大小限制。")
        if not message.get("more_body", False):
            return body
