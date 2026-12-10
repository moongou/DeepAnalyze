"""管理接口：模型、数据源与业务知识。逻辑都在应用后端里，这里只做参数整理与密钥遮蔽。"""
from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import tempfile
from functools import partial
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from .admin_common import ApiError, BackendUnavailable, json_response, protected, read_json
from .agent_bridge import json_safe
from .services import Services

LOG = logging.getLogger(__name__)
# 与应用自己的单文件上限（demo/chat/business_knowledge/models.py 的 MAX_FILE_BYTES）一致：
# 放行更大的文件只会在应用那里被记成一次导入失败。
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
# 应用导入结果里的成功状态；其余（failed、needs_conversion 以及未知状态）一律按失败交给页面。
IMPORT_OK_STATUSES = frozenset({"imported", "updated", "unchanged"})


async def call(function, /, *args, **kwargs):
    """桥接方法是同步的（内部自行等待后端），放到线程里执行，不占用事件循环。"""
    return await run_in_threadpool(partial(function, *args, **kwargs))


def agent_of(services: Services):
    if services.agent is None:
        raise BackendUnavailable("应用后端未加载：当前以诊断模式运行，无法使用模型、数据源与分析功能。")
    return services.agent


def bounded_int(value, default: int, low: int, high: int, label: str) -> int:
    try:
        number = int(default if value in (None, "") else value)
    except (TypeError, ValueError):
        raise ApiError(f"{label}必须是整数。") from None
    if not low <= number <= high:
        raise ApiError(f"{label}的取值范围：{low}–{high}。")
    return number


# 知识库文件打不开的几种 SQLite 报错：文件或所在目录服务账户写不了、只读文件系统、磁盘满。
_STORAGE_ERRORS = ("unable to open database file", "attempt to write a readonly database", "database or disk is full")


def knowledge_unreadable(error: Exception) -> bool:
    if isinstance(error, PermissionError):
        return True
    return isinstance(error, sqlite3.OperationalError) and any(text in str(error) for text in _STORAGE_ERRORS)


def knowledge_route(handler):
    """业务知识接口：服务账户读写不了知识库目录时，给出原因和处理办法，而不是“服务内部错误”。

    多见于把别处复制来的目录放进数据目录后没有改属主（切换手册里“带入旧业务知识库”一步）。
    """
    @protected
    async def wrapped(request: Request) -> Response:
        try:
            return await handler(request)
        except Exception as failure:
            if not knowledge_unreadable(failure):
                raise
            LOG.warning("服务账户无法读写业务知识库目录：%s", failure)
            raise ApiError(
                "服务账户无法读写业务知识库目录（数据目录下 configs/<账户>/business_knowledge）。"
                "把别处复制来的目录放进数据目录后，要把它改归服务账户所有；也请检查磁盘空间。处理后重启服务再试。"
            ) from None
    return wrapped


def create_config_routes(services: Services) -> list[Route]:
    @protected
    async def get_models(request: Request) -> Response:
        return json_response({"config": await call(agent_of(services).model_config)})

    @protected
    async def put_models(request: Request) -> Response:
        roles = (await read_json(request)).get("roles")
        if not isinstance(roles, dict) or not roles:
            raise ApiError("请提供要保存的模型角色配置。")
        agent = agent_of(services)
        result = await call(agent.save_model_config, roles)
        LOG.info("模型配置已更新：%s", ", ".join(sorted(roles)))
        return json_response({"ok": True, "result": result, "config": await call(agent.model_config)})

    @protected
    async def delete_model(request: Request) -> Response:
        payload = await read_json(request)
        agent = agent_of(services)
        result = await call(agent.delete_model, str(payload.get("id") or ""), str(payload.get("role") or ""))
        return json_response({"ok": True, "result": result, "config": await call(agent.model_config)})

    @protected
    async def test_model(request: Request) -> Response:
        payload = await read_json(request)
        result = await call(
            agent_of(services).test_model, payload.get("config") or {}, str(payload.get("role") or "analysis"),
        )
        LOG.info("模型连通测试：%s", result.get("message") or "完成")
        return json_response(result)

    @protected
    async def discover_models(request: Request) -> Response:
        payload = await read_json(request)
        return json_response(await call(agent_of(services).list_models, payload.get("config") or {}))

    @protected
    async def get_sources(request: Request) -> Response:
        return json_response({"connections": await call(agent_of(services).data_sources)})

    @protected
    async def put_source(request: Request) -> Response:
        connection = (await read_json(request)).get("connection")
        if not isinstance(connection, dict) or not isinstance(connection.get("config"), dict):
            raise ApiError("数据源必须包含有效的 config 对象。")
        agent = agent_of(services)
        result = await call(agent.save_data_source, connection)
        LOG.info("数据源已保存：%s", connection.get("label") or connection.get("id"))
        return json_response({"ok": True, "result": result, "connections": await call(agent.data_sources)})

    @protected
    async def delete_source(request: Request) -> Response:
        source_id = str((await read_json(request)).get("id") or "")
        agent = agent_of(services)
        result = await call(agent.delete_data_source, source_id)
        LOG.info("数据源已删除：%s", source_id)
        return json_response({"ok": True, "result": result, "connections": await call(agent.data_sources)})

    @protected
    async def test_source(request: Request) -> Response:
        payload = await read_json(request)
        result = await call(
            agent_of(services).test_data_source, str(payload.get("db_type") or ""), payload.get("config") or {},
            source_id=str(payload.get("source_id") or ""),
        )
        LOG.info("数据源连通测试：%s", result.get("message") or "完成")
        return json_response(result)

    async def stored_source(services: Services, source_id: str) -> dict:
        agent = agent_of(services)
        return agent.find_source(await call(agent.data_sources, mask=False), source_id)

    @protected
    async def source_tables(request: Request) -> Response:
        payload = await read_json(request)
        source = await stored_source(services, str(payload.get("source_id") or ""))
        result = await call(
            agent_of(services).list_tables,
            str(source.get("dbType") or source.get("db_type") or ""), source.get("config") or {},
            query=str(payload.get("query") or "")[:200],
            offset=bounded_int(payload.get("offset"), 0, 0, 10_000_000, "偏移"),
            limit=bounded_int(payload.get("limit"), 50, 1, 500, "每页数量"),
        )
        return json_response(result)

    @protected
    async def source_table(request: Request) -> Response:
        table_name = str(request.query_params.get("table") or "").strip()
        if not table_name:
            raise ApiError("请指定表名。")
        source = await stored_source(services, str(request.path_params["source_id"]))
        return json_response(await call(agent_of(services).describe_table, source, table_name, sample_rows=10))

    @knowledge_route
    async def knowledge_state(request: Request) -> Response:
        return json_response({"stats": json_safe(await call(agent_of(services).knowledge_stats))})

    @knowledge_route
    async def knowledge_search(request: Request) -> Response:
        query = str(request.query_params.get("q") or "").strip()
        if not query:
            raise ApiError("请输入检索词。")
        limit = bounded_int(request.query_params.get("limit"), 10, 1, 50, "条数")
        return json_response({"hits": await call(agent_of(services).knowledge_search, query, limit)})

    @knowledge_route
    async def knowledge_ingest(request: Request) -> Response:
        form = await request.form()
        upload = form.get("file")
        filename = str(getattr(upload, "filename", "") or "")
        if upload is None or not filename:
            raise ApiError("请选择要导入的文件。")
        if getattr(upload, "size", 0) and upload.size > MAX_UPLOAD_BYTES:
            raise ApiError(f"文件超过 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB 上限。")
        namespace = str(form.get("namespace") or "default").strip() or "default"
        # 只取文件名部分：暂存目录里不按上传文件名建子目录，它同时是这条知识在知识域里的出处标识。
        name = Path(filename.replace("\\", "/")).name
        if not name or name in (".", ".."):
            raise ApiError("文件名无效，请改名后重试。")
        staging = services.service_dir / "cache" / "uploads"
        staging.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix="upload-", dir=str(staging)))
        try:
            content = await upload.read()
            if len(content) > MAX_UPLOAD_BYTES:
                raise ApiError(f"文件超过 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB 上限。")
            target = temporary / name
            await run_in_threadpool(target.write_bytes, content)
            result = await call(agent_of(services).ingest_knowledge, target, namespace)
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
        status = str(result.get("status") or "")
        LOG.info("业务知识导入：%s（%s）", filename, status)
        if status not in IMPORT_OK_STATUSES:
            # 应用已经把这次失败记进知识库（页面上的“失败”计数会变），这里把应用给出的原因交给页面。
            raise ApiError(str(result.get("error") or "文件导入失败，请检查文件格式后重试。"))
        return json_response({
            "ok": True, "file": filename, "result": json_safe(result),
            "stats": json_safe(await call(agent_of(services).knowledge_stats)),
        })

    @knowledge_route
    async def descriptions(request: Request) -> Response:
        """表描述：原样转给应用自己的接口（进程内调用）。

        去掉 ``/admin/api/descriptions`` 后的路径、查询参数和请求体与网页版的 ``/api/table-descriptions`` 相同，
        上传资料用 multipart（字段名 ``files``）。整理、确认、关联这些规则只在应用里有一份。
        """
        agent = agent_of(services)
        suffix = "/" + "/".join(part for part in str(request.path_params["path"] or "").split("/") if part)
        if request.method == "POST" and (request.headers.get("content-type") or "").startswith("multipart/form-data"):
            form = await request.form()
            try:
                files = [(str(getattr(upload, "filename", "") or ""), await upload.read()) for upload in form.getlist("files")]
                result = await call(agent.description_request, "POST", suffix, files=files)
            finally:
                await form.close()
        else:
            raw = await request.body()
            try:
                body = json.loads(raw) if raw else None
            except ValueError:
                raise ApiError("请求内容不是有效的 JSON。") from None
            result = await call(
                agent.description_request, request.method, suffix, query=str(request.query_params), json_body=body,
            )
        return json_response(json_safe(result))

    return [
        Route("/admin/api/models", get_models, methods=["GET"]),
        Route("/admin/api/models", put_models, methods=["PUT"]),
        Route("/admin/api/models/delete", delete_model, methods=["POST"]),
        Route("/admin/api/models/test", test_model, methods=["POST"]),
        Route("/admin/api/models/discover", discover_models, methods=["POST"]),
        Route("/admin/api/sources", get_sources, methods=["GET"]),
        Route("/admin/api/sources", put_source, methods=["PUT"]),
        Route("/admin/api/sources/delete", delete_source, methods=["POST"]),
        Route("/admin/api/sources/test", test_source, methods=["POST"]),
        Route("/admin/api/sources/tables", source_tables, methods=["POST"]),
        Route("/admin/api/sources/{source_id}/table", source_table, methods=["GET"]),
        Route("/admin/api/knowledge", knowledge_state, methods=["GET"]),
        Route("/admin/api/knowledge/search", knowledge_search, methods=["GET"]),
        Route("/admin/api/knowledge/ingest", knowledge_ingest, methods=["POST"]),
        Route("/admin/api/descriptions/{path:path}", descriptions, methods=["GET", "POST", "PATCH", "DELETE"]),
    ]
