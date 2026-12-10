"""对应用后端的薄封装：只调用 ``backend.py`` 中已有的函数，不复制其逻辑。

桥接方法全部是同步的：后端的接口函数多为 ``async def``，内部却执行同步的网络与
数据库调用，所以每次调用都放进一个独立线程（并为其运行一个事件循环）执行，调用方
（管理接口或 MCP 工具的工作线程）只需要等待结果，服务的事件循环不会被阻塞。
"""
from __future__ import annotations

import asyncio
import base64
import inspect
import json
import logging
import math
import re
import secrets
import threading
from urllib.parse import urlencode
from pathlib import Path
from typing import Any, Callable

LOG = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 120.0
# 管理页读取配置时，密钥字段以此占位符代替；保存时仍为占位符的字段沿用已存密钥。
SECRET_PLACEHOLDER = "__KEEP__"
SECRET_KEY_PARTS = ("password", "passwd", "secret", "apikey", "api_key", "access_key", "token")
# 应用在数据库报错末尾附带的容器修复命令块（供其前端解析）。本服务不在容器中运行，直接去除。
_DOCKER_FIX = re.compile(r"\n*\[\[DOCKER_FIX\]\].*?\[\[/DOCKER_FIX\]\]", re.S)


class AgentError(RuntimeError):
    """后端调用失败；消息可直接展示。"""


def is_secret_key(key: Any) -> bool:
    folded = str(key or "").replace("-", "_").casefold()
    return any(part in folded for part in SECRET_KEY_PARTS)


def mask_mapping(mapping: dict) -> dict:
    return {
        key: (SECRET_PLACEHOLDER if is_secret_key(key) and value else value)
        for key, value in mapping.items()
    }


def restore_secrets(incoming: dict, stored: dict) -> dict:
    merged = dict(incoming)
    for key, value in incoming.items():
        if value == SECRET_PLACEHOLDER and is_secret_key(key):
            merged[key] = stored.get(key, "")
    return merged


def json_safe(value: Any) -> Any:
    """Convert query results to JSON values; decimals and dates stay text, never floats."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return str(value)


def clean_messages(value: Any) -> Any:
    """Strip the container repair block from backend messages and clarify host-side DNS failures."""
    if isinstance(value, str):
        if "[[DOCKER_FIX]]" not in value and "域名解析失败" not in value:
            return value
        text = _DOCKER_FIX.sub("", value).rstrip()
        if "域名解析失败" in text:
            text += "\n提示：本服务不在容器中运行，请直接在当前主机检查该域名的 DNS 解析或 /etc/hosts 映射。"
        return text
    if isinstance(value, dict):
        return {key: clean_messages(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_messages(item) for item in value]
    return value


def _message(error: BaseException) -> str:
    detail = getattr(error, "detail", None)  # fastapi.HTTPException
    text = str(detail or error).strip() or error.__class__.__name__
    return text[:500]


def call_sync(function: Callable, /, *args, timeout: float = DEFAULT_TIMEOUT_SECONDS, **kwargs) -> Any:
    """Run one backend function in a dedicated daemon thread and normalize its failures."""
    outcome: dict[str, Any] = {}

    def invoke() -> None:
        try:
            result = function(*args, **kwargs)
            if inspect.isawaitable(result):
                result = asyncio.run(result)
            outcome["result"] = result
        except BaseException as failure:
            outcome["failure"] = failure

    thread = threading.Thread(target=invoke, daemon=True, name="backend-call")
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        # 超时后线程仍在后台等待后端返回；它不持有任何服务状态，可以直接放弃。
        raise AgentError(f"后端调用超过 {int(timeout)} 秒未返回，请检查网络或服务状态后重试。")
    failure = outcome.get("failure")
    if failure is not None:
        if isinstance(failure, AgentError):
            raise failure
        raise AgentError(_message(failure)) from failure
    return outcome.get("result")


def multipart_body(files: list[tuple[str, bytes]]) -> tuple[bytes, str]:
    """把（文件名, 内容）拼成 multipart/form-data；字段名固定为 files，是应用上传接口读取的名字。"""
    boundary = "----deepanalyze" + secrets.token_hex(16)
    parts: list[bytes] = []
    for filename, content in files:
        name = Path(str(filename or "").replace("\\", "/")).name.replace('"', "'") or "file"
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        parts.extend((head, bytes(content), b"\r\n"))
    parts.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def response_detail(payload: Any) -> str:
    """应用接口出错时的说明文字：``detail`` 是一句话，或参数校验出的条目列表。"""
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str) and detail.strip():
        return detail.strip()[:500]
    if isinstance(detail, list):
        items = [str(item.get("msg") if isinstance(item, dict) else item) for item in detail]
        return "；".join(item for item in items if item)[:500] or "请求内容无效。"
    return "应用接口没有接受这次请求。"


async def _asgi_call(app: Any, scope: dict, body: bytes) -> tuple[int, bytes]:
    chunks: list[bytes] = []
    status = 0
    delivered = False

    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(bytes(message.get("body") or b""))

    await app(scope, receive, send)
    return status, b"".join(chunks)


def app_json_request(app: Any, method: str, path: str, token: str, *, query: str = "", body: bytes = b"",
                     content_type: str = "application/json") -> dict:
    """在进程内直接调用应用自己的 ASGI 接口，不经过网络；带上的令牌由应用照常校验账户。

    管理页与 MCP 工具因此复用应用的接口（参数校验、限额、错误文字都只有一份）。不是 2xx 时抛 AgentError。
    """
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
        "method": method.upper(), "scheme": "http", "path": path, "root_path": "",
        "query_string": query.encode("utf-8"), "headers": [
            (b"host", b"127.0.0.1"), (b"content-type", content_type.encode("latin-1")),
            (b"content-length", str(len(body)).encode("ascii")), (b"authorization", f"Bearer {token}".encode("ascii")),
        ],
        "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 0),
    }
    status, raw = asyncio.run(_asgi_call(app, scope, body))
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else None
    except ValueError:
        payload = None
    if status < 200 or status >= 300 or not isinstance(payload, dict):
        raise AgentError(response_detail(payload) if isinstance(payload, dict) else f"应用接口返回了 HTTP {status}。")
    return payload


def resolve_analysis_provider(backend: Any, owner: str) -> dict | None:
    """Saved provider for the analysis role, or None to let the backend use its environment default."""
    provider, _role = backend._resolve_saved_model_provider(owner, "analysis")
    if not provider:
        return None
    return backend.normalize_model_provider_config(provider)


class AgentBridge:
    def __init__(self, backend: Any, services: Any):
        self.backend = backend
        self.services = services

    @property
    def owner(self) -> str:
        return self.services.settings.owner

    # ---- 模型 ----

    def model_config(self) -> dict:
        data = call_sync(self.backend.get_user_model_configs, self.owner)
        for role in (data.get("roles") or {}).values():
            role["providers"] = [self._mask_provider(provider) for provider in role.get("providers", [])]
        data["providers"] = [self._mask_provider(provider) for provider in data.get("providers", [])]
        return data

    def save_model_config(self, roles: dict) -> dict:
        current = call_sync(self.backend.get_user_model_configs, self.owner)
        restored = {}
        for role, payload in (roles or {}).items():
            stored = {
                str(provider.get("id")): provider
                for provider in (current.get("roles") or {}).get(role, {}).get("providers", [])
            }
            providers = []
            for provider in (payload or {}).get("providers", []):
                merged = restore_secrets(provider, stored.get(str(provider.get("id")), {}))
                headers = merged.get("headers")
                if isinstance(headers, dict):
                    stored_headers = stored.get(str(provider.get("id")), {}).get("headers") or {}
                    merged["headers"] = restore_secrets(headers, stored_headers)
                providers.append(merged)
            restored[role] = {**payload, "providers": providers}
        return call_sync(self.backend.save_user_model_config, {"username": self.owner, "roles": restored})

    def delete_model(self, provider_id: str, role: str = "") -> dict:
        return call_sync(
            self.backend.delete_user_model_config, {"username": self.owner, "id": provider_id, "role": role},
        )

    def test_model(self, config: dict, role: str = "analysis") -> dict:
        config = self._unmask_test_config(config)
        return call_sync(self.backend.test_model_connection, {"config": config, "role": role}, timeout=90)

    def list_models(self, config: dict) -> dict:
        return call_sync(
            self.backend.list_model_names, {"config": self._unmask_test_config(config)}, timeout=60,
        )

    def analysis_provider(self) -> dict | None:
        return resolve_analysis_provider(self.backend, self.owner)

    def _mask_provider(self, provider: dict) -> dict:
        masked = mask_mapping(provider)
        headers = provider.get("headers")
        if isinstance(headers, dict):
            masked["headers"] = mask_mapping(headers)
        return masked

    def _unmask_test_config(self, config: dict) -> dict:
        """A test request may carry placeholders; substitute the stored secrets before testing."""
        current = call_sync(self.backend.get_user_model_configs, self.owner)
        stored = next(
            (
                provider
                for role in (current.get("roles") or {}).values()
                for provider in role.get("providers", [])
                if provider.get("id") == config.get("id")
            ),
            {},
        )
        merged = restore_secrets(config, stored)
        if isinstance(merged.get("headers"), dict):
            merged["headers"] = restore_secrets(merged["headers"], stored.get("headers") or {})
        return merged

    # ---- 数据源 ----

    def data_sources(self, *, mask: bool = True) -> list[dict]:
        data = call_sync(self.backend.get_user_db_configs, self.owner)
        connections = [dict(connection) for connection in data.get("connections", [])]
        if mask:
            for connection in connections:
                connection["config"] = mask_mapping(connection.get("config") or {})
        return connections

    def find_source(self, connections: list[dict], source_id: str) -> dict:
        for connection in connections:
            if str(connection.get("id") or "") == source_id:
                return connection
        raise AgentError("数据源不存在，请先在管理页保存。")

    def save_data_source(self, connection: dict) -> dict:
        # 标识为空表示新建：去掉 id，交给应用的存储生成（它只接受缺失或非空的标识）。
        if not str(connection.get("id") or "").strip():
            connection = {key: value for key, value in connection.items() if key != "id"}
        stored = next((item for item in self.data_sources(mask=False)
                       if item.get("id") == connection.get("id")), {})
        payload = {**connection, "config": restore_secrets(connection.get("config") or {}, stored.get("config") or {})}
        return call_sync(self.backend.save_user_db_config, {"username": self.owner, "connection": payload})

    def delete_data_source(self, source_id: str) -> dict:
        return call_sync(self.backend.delete_user_db_config, {"username": self.owner, "id": source_id})

    def test_data_source(self, db_type: str, config: dict, *, source_id: str = "") -> dict:
        if source_id:
            stored = next((item for item in self.data_sources(mask=False)
                           if item.get("id") == source_id), {})
            config = restore_secrets(config, stored.get("config") or {})
        return clean_messages(call_sync(self.backend.test_db_connection, {"db_type": db_type, "config": config}))

    def list_tables(self, db_type: str, config: dict, *, query: str = "", offset: int = 0, limit: int = 200) -> dict:
        if self.backend.normalize_db_type(db_type) == "maxcompute":
            # owner 只在进程内调用时使用：关键字可以同时按该账户表目录里的字段名找表。
            return clean_messages(call_sync(self.backend.list_database_tables, {
                "db_type": db_type, "config": config, "query": query, "offset": offset, "limit": limit,
            }, owner=self.owner))
        return call_sync(self._list_relational_tables, db_type, config, query, offset, limit)

    def _list_relational_tables(self, db_type: str, config: dict, query: str, offset: int, limit: int) -> dict:
        backend = self.backend
        engine = backend.build_db_engine(db_type, config)
        try:
            inspector = backend.sqlalchemy_inspect(engine)
            targets = backend._preview_table_targets(inspector, backend.get_db_protocol_type(backend.normalize_db_type(db_type)))
        finally:
            engine.dispose()
        folded = str(query or "").strip().casefold()
        names = [backend._preview_table_id(schema, table) for schema, table in targets]
        matched = [name for name in names if not folded or folded in name.casefold()]
        return {
            "success": True,
            "tables": [{"name": name, "display_name": name} for name in matched[offset:offset + limit]],
            "total_available": len(names), "total_matched": len(matched), "offset": offset, "limit": limit,
            "has_more": offset + limit < len(matched),
        }

    def describe_table(self, source: dict, table_name: str, *, sample_rows: int = 0) -> dict:
        db_type = str(source.get("dbType") or source.get("db_type") or "")
        config = source.get("config") or {}
        normalized = self.backend.normalize_db_type(db_type)
        if normalized == "maxcompute":
            described = call_sync(self._describe_maxcompute_table, config, table_name)
        elif normalized in self.backend._NON_SQLALCHEMY_TYPES:
            raise AgentError("当前数据源类型不支持查看表结构。")
        else:
            described = call_sync(self._describe_relational_table, normalized, config, table_name)
        if sample_rows > 0:
            preview = call_sync(
                self.backend.preview_database_table_rows, self.owner, source["id"], table_name,
            )
            described["sample_rows"] = {
                "columns": list(preview.get("columns") or []),
                "rows": [json_safe(row) for row in preview.get("rows") or []],
            }
        return described

    def _describe_maxcompute_table(self, config: dict, table_name: str) -> dict:
        backend = self.backend
        client = backend._build_maxcompute_client(config)
        schema_name = backend._maxcompute_schema_name(config)
        table = backend._maxcompute_table_object(client, table_name, schema_name)
        schema = backend._maxcompute_table_schema(table)

        def column(item: Any) -> dict:
            return {
                "name": str(getattr(item, "name", "") or ""),
                "type": str(getattr(item, "type", "") or ""),
                "comment": str(getattr(item, "comment", "") or ""),
            }

        partitions = [column(item) for item in (getattr(schema, "partitions", ()) or ())]
        return {
            "table_name": table_name, "schema": schema_name,
            "comment": backend._maxcompute_comment(table),
            "columns": [column(item) for item in (getattr(schema, "columns", ()) or ())],
            "partition_columns": partitions,
        }

    def _describe_relational_table(self, db_type: str, config: dict, table_name: str) -> dict:
        backend = self.backend
        engine = backend.build_db_engine(db_type, config)
        try:
            inspector = backend.sqlalchemy_inspect(engine)
            schema_name = None
            if "." in table_name:
                schema_name, table_name = table_name.split(".", 1)
            comment = backend._preview_comment(inspector, table_name, schema_name)
            columns = [
                {
                    "name": str(column.get("name") or ""),
                    "type": str(column.get("type") or ""),
                    "comment": str(column.get("comment") or ""),
                    "nullable": column.get("nullable", True),
                }
                for column in inspector.get_columns(table_name, schema=schema_name)
            ]
        finally:
            engine.dispose()
        return {"table_name": table_name, "schema": schema_name or "", "comment": comment, "columns": columns}

    def query(self, source: dict, sql: str, *, max_rows: int) -> dict:
        """Read-only preview query; the backend validates the statement and reads in memory."""
        body = {
            "db_type": str(source.get("dbType") or source.get("db_type") or ""),
            "config": source.get("config") or {},
            "sql": sql, "preview": True, "max_rows": max_rows,
        }
        result = call_sync(self.backend.execute_db_sql, body)
        if not result.get("success"):
            raise AgentError(str(clean_messages(result.get("message")) or "查询失败。"))
        return {
            "columns": [str(column) for column in result.get("columns") or []],
            "rows": [json_safe(dict(row)) for row in result.get("rows") or []],
            "row_count": int(result.get("row_count") or 0),
            "truncated": bool(result.get("truncated")),
            "reader_mode": result.get("reader_mode"),
            "tunnel_fallback": result.get("tunnel_fallback"),
            "message": clean_messages(result.get("message")),
        }

    # ---- 业务知识 ----

    def knowledge_store(self):
        from business_knowledge.store import KnowledgeStore

        root = Path(self.backend._get_user_config_dir(self.owner)) / "business_knowledge"
        return KnowledgeStore(root)

    def knowledge_stats(self) -> dict:
        store = self.knowledge_store()
        return {**store.stats(), "enabled": store.is_enabled(), "root": str(store.root)}

    def knowledge_search(self, query: str, limit: int) -> list[dict]:
        return json_safe(self.knowledge_store().search(query, limit=limit))

    def ingest_knowledge(self, path: Path, namespace: str) -> dict:
        """管理页的单文件导入：只按规则解析，不调用模型；文件名是这条知识在知识域里的出处标识。

        应用自己的 ``ingest_file`` 把解析失败、需要先转换等情况作为结果返回（``status`` 为
        ``failed`` 或 ``needs_conversion``），不抛异常；这里原样交给管理接口去展示。
        """
        result = self.knowledge_store().ingest_file(Path(path), namespace=namespace, understanding="rules")
        return json_safe(result)

    # ---- 表业务描述 ----

    def description_request(
        self, method: str, path: str, *, query: str = "", json_body: Any = None, files: list[tuple[str, bytes]] | None = None,
    ) -> dict:
        """表描述的读写都交给应用自己的接口（``/api/table-descriptions/*``，进程内调用）。

        网页版与管理页因此是同一份数据、同一套规则（原件按内容去重、已确认的内容不被整理覆盖、
        人工关联只认已保存的数据源）。``path`` 是接口去掉前缀后的部分，``query`` 是原样的查询串。
        """
        method = method.upper()
        if method not in ("GET", "POST", "PATCH", "DELETE"):
            raise AgentError("不支持的请求方法。")
        body, content_type = b"", "application/json"
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        if files:
            if method != "POST" or json_body is not None:
                raise AgentError("上传资料只能是单独的 POST 请求。")
            body, content_type = multipart_body(files)
        # 令牌只在本进程内使用，不会写日志或返回给调用方；过期时间沿用应用自己的设置。
        token = self.backend.create_jwt_token(self.owner)
        return call_sync(
            app_json_request, self.backend.app, method, f"/api/table-descriptions{path}", token,
            query=query, body=body, content_type=content_type,
            timeout=300.0 if files else DEFAULT_TIMEOUT_SECONDS,
        )

    def description_search(self, query: str, limit: int) -> list[dict]:
        """与检索词相关的表描述（名称、业务名、别名、字段或正文命中），给 MCP 的业务知识检索工具用。"""
        page = self.description_request("GET", "/tables", query=urlencode({"q": query, "limit": limit, "offset": 0}))
        hits = []
        for item in page.get("items") or []:
            hits.append({
                "type": "table_description", "table": str(item.get("name") or ""), "status": item.get("status"),
                "business_name": str(item.get("business_name") or ""), "aliases": list(item.get("aliases") or []),
                "summary": str(item.get("summary") or ""), "grain": str(item.get("grain") or ""),
                "caliber": str(item.get("caliber") or ""), "caveats": str(item.get("caveats") or ""),
                "fields": [{"name": str(field.get("name") or ""), "meaning": str(field.get("meaning") or ""),
                            "codes": str(field.get("codes") or "")} for field in item.get("fields") or []],
                "physical_tables": [f"{link.get('label') or link.get('source_id')} › {link.get('physical')}"
                                    for link in item.get("links") or []],
            })
        return hits
