"""Authenticated API for portable, per-account offline business knowledge."""

from dataclasses import dataclass
import inspect
import json
import logging
from pathlib import Path, PurePosixPath, PureWindowsPath
import tempfile
from typing import Any, Callable, Literal, Mapping, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationError
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse

from . import api_limits as limits
from .api_limits import BusinessKnowledgeBodyLimitMiddleware
from .interpretation import LLMLayoutInterpreter
from .store import KnowledgeStore
from .identity import valid_username as _valid_username
from .reconciliation import build_reconciliation_report


LOGGER = logging.getLogger(__name__)
COPY_CHUNK_BYTES = 64 * 1024
MAX_SOURCE_PATH_LENGTH = 2048
IMPORT_STATUSES = ("imported", "updated", "unchanged", "failed", "needs_conversion")


class KnowledgeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


class ReconciliationRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: StrictStr
    sample_rows: StrictInt = Field(default=10, ge=1, le=10)


class DatabaseFullSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: StrictStr
    sample_rows: StrictInt = Field(default=1, ge=1, le=10)


class ReconciliationApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_ids: Tuple[StrictStr, ...]


def _namespace(value: str) -> str:
    if not value.strip() or len(value) > 100 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise HTTPException(422, "知识域名称不能为空，且最多为 100 个字符。")
    return value.strip()


def _source_path(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_SOURCE_PATH_LENGTH:
        raise HTTPException(422, "文件相对路径格式无效。")
    normalized = value.replace("\\", "/")
    if (
        PurePosixPath(normalized).is_absolute() or PureWindowsPath(value).drive
        or any(part in (".", "..") for part in normalized.split("/"))
        or any(char == ":" or ord(char) < 32 or ord(char) == 127 for char in normalized)
    ):
        raise HTTPException(422, "文件路径必须是安全的相对路径，不能包含父目录或绝对路径。")
    return str(PurePosixPath(normalized))


async def _safe_call(operation: Callable, *args, **kwargs):
    try:
        return await run_in_threadpool(operation, *args, **kwargs)
    except Exception:
        LOGGER.exception("Business knowledge operation failed")
        raise HTTPException(503, "知识库暂时无法访问，请稍后重试或检查本机存储空间。") from None


async def _table_call(operation: Callable, *args):
    try:
        return await run_in_threadpool(operation, *args)
    except LookupError:
        raise HTTPException(404, "未找到指定的数据源或数据表，请重新检索后选择。") from None
    except ValueError as error:
        raise HTTPException(422, str(error)[:240] or "表预览请求无效。") from None
    except Exception:
        LOGGER.exception("Database table preview failed")
        raise HTTPException(503, "数据表样例暂时无法读取，请检查数据源连接和访问权限。") from None


async def _reconciliation_call(operation: Callable, *args):
    try:
        return await run_in_threadpool(operation, *args)
    except LookupError:
        raise HTTPException(404, "未找到指定的数据源或探查报告，请重新选择后重试。") from None
    except ValueError as error:
        raise HTTPException(422, str(error)[:240] or "数据库探查请求无效。") from None
    except Exception:
        LOGGER.exception("Database reconciliation failed")
        raise HTTPException(503, "数据库探查或知识库订正暂时无法完成，请检查数据源连接和本机存储空间。") from None


def _selector(value: str, label: str, maximum: int) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > maximum or any(ord(char) < 32 or ord(char) == 127 for char in normalized):
        raise HTTPException(422, f"{label}格式无效。")
    return normalized


def _known_table_names(hits: list) -> Tuple[str, ...]:
    names = tuple(
        str(hit.get("table_name") or "").strip()
        for hit in hits if isinstance(hit, Mapping) and str(hit.get("table_name") or "").strip()
    )
    return tuple(dict.fromkeys(names))[:50]


def _preview_payload(payload: Any) -> dict:
    if not isinstance(payload, Mapping):
        raise ValueError("数据表样例结果无效。")
    columns = tuple(str(value) for value in payload.get("columns", ()) if str(value))[:128]
    rows = tuple(row for row in payload.get("rows", ()) if isinstance(row, Mapping))[:10]
    return {
        "source_id": str(payload.get("source_id") or ""),
        "source_label": str(payload.get("source_label") or ""),
        "table_id": str(payload.get("table_id") or ""),
        "display_name": str(payload.get("display_name") or ""),
        "columns": list(columns),
        "rows": [{column: row.get(column) for column in columns} for row in rows],
        "row_limit": 10,
    }


async def _upload_form(request: Request, max_files: int = limits.MAX_FILES_PER_BATCH, max_fields: int = 6, max_part_size: int = limits.MAX_FORM_FIELD_BYTES) -> FormData:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(415, "请使用 multipart/form-data 上传文件。")
    try:
        return await request.form(
            max_files=max_files, max_fields=max_fields, max_part_size=max_part_size,
        )
    except StarletteHTTPException as exc:
        detail = str(exc.detail)
        if detail == limits.BODY_TOO_LARGE or "Too many files" in detail:
            raise HTTPException(413, "上传请求超过限制，请减少本批文件数量或大小。") from None
        raise HTTPException(400, "上传表单无效，请重新选择文件。") from None
    except Exception:
        LOGGER.exception("Invalid business knowledge multipart upload")
        raise HTTPException(400, "上传表单无效，请重新选择文件。") from None


def _understanding(form: FormData) -> Tuple[str, dict]:
    mode = form.get("understanding", "rules")
    if not isinstance(mode, str) or mode not in {"auto", "rules", "llm"}:
        raise HTTPException(422, "智能理解模式必须是 auto、rules 或 llm。")
    raw = form.get("model_provider")
    if raw is None:
        return mode, {}
    if not isinstance(raw, str) or len(raw) > 64 * 1024:
        raise HTTPException(422, "模型配置格式无效或过大。")
    try:
        provider = json.loads(raw)
    except (TypeError, ValueError):
        raise HTTPException(422, "模型配置必须是 JSON 对象。") from None
    if not isinstance(provider, dict):
        raise HTTPException(422, "模型配置必须是 JSON 对象。")
    return mode, provider


def _upload_metadata(form: FormData) -> Tuple[Tuple[UploadFile, ...], Tuple[str, ...], str, str, dict]:
    files = tuple(form.getlist("files"))
    if not files or any(not isinstance(file, UploadFile) for file in files):
        raise HTTPException(422, "请选择要导入的文件。")
    if len(files) > limits.MAX_FILES_PER_BATCH:
        raise HTTPException(413, "本批文件数量超过限制。")
    if any(file.size is not None and file.size > limits.MAX_FILE_BYTES for file in files):
        raise HTTPException(413, "单个文件超过大小限制，请拆分后重试。")
    filename_paths = tuple(_source_path(file.filename) for file in files)
    namespace_value = form.get("namespace", "default")
    if not isinstance(namespace_value, str):
        raise HTTPException(422, "知识域名称格式无效。")
    raw_paths = form.get("relative_paths")
    if raw_paths is None:
        mode, provider = _understanding(form)
        return files, filename_paths, _namespace(namespace_value), mode, provider
    try:
        parsed_paths = json.loads(raw_paths) if isinstance(raw_paths, str) else None
    except (ValueError, TypeError):
        raise HTTPException(422, "相对路径必须是与文件一一对应的 JSON 字符串数组。") from None
    if not isinstance(parsed_paths, list) or len(parsed_paths) != len(files):
        raise HTTPException(422, "相对路径数量必须与上传文件数量一致。")
    mode, provider = _understanding(form)
    return files, tuple(_source_path(path) for path in parsed_paths), _namespace(namespace_value), mode, provider


def _copy_upload(upload: UploadFile, destination: Path, maximum: Optional[int] = None) -> None:
    maximum = limits.MAX_FILE_BYTES if maximum is None else maximum
    size = 0
    upload.file.seek(0)
    with destination.open("xb") as output:
        while True:
            chunk = upload.file.read(COPY_CHUNK_BYTES)
            if not chunk:
                return
            size += len(chunk)
            if size > maximum:
                raise HTTPException(413, "单个文件超过大小限制，请拆分后重试。")
            output.write(chunk)


def _import_failure(source_path: str, namespace: str) -> dict:
    return {
        "source_path": source_path, "namespace": namespace, "status": "failed",
        "document_id": None, "entry_count": 0, "warnings": [],
        "error": "文件导入失败，请检查文件是否损坏以及本机存储空间。",
    }


def _interpreter(
    factory: Optional[Callable[[dict], LLMLayoutInterpreter]], provider: dict,
) -> Optional[LLMLayoutInterpreter]:
    if factory is None:
        return None
    try:
        return factory(provider)
    except Exception:
        LOGGER.exception("Unable to initialize business knowledge layout interpreter")

        def unavailable(_system: str, _prompt: str) -> str:
            raise RuntimeError("解析模型配置不可用。") from None

        return LLMLayoutInterpreter(unavailable, "unavailable")


def _ingest_upload(
    store: KnowledgeStore, upload: UploadFile, source_path: str, namespace: str,
    interpreter: Optional[LLMLayoutInterpreter] = None, understanding: str = "rules",
):
    try:
        with tempfile.TemporaryDirectory(prefix="deepanalyze-knowledge-import-") as directory:
            destination = Path(directory) / PurePosixPath(_source_path(upload.filename)).name
            _copy_upload(upload, destination)
            if interpreter is None and understanding == "rules":
                return store.ingest_file(destination, source_path=source_path, namespace=namespace)
            return store.ingest_file(destination, source_path=source_path, namespace=namespace,
                                     interpreter=interpreter, understanding=understanding)
    except HTTPException:
        raise
    except Exception:
        LOGGER.exception("Business knowledge file import failed")
        return _import_failure(source_path, namespace)


async def _restore_backup(request: Request, store: KnowledgeStore) -> dict:
    form = await _upload_form(request, max_files=1, max_fields=1, max_part_size=limits.MAX_RESTORE_BYTES)
    try:
        backup = form.get("backup")
        if not isinstance(backup, UploadFile) or not backup.filename:
            raise HTTPException(422, "请选择要还原的 SQLite 备份文件。")
        if backup.size is not None and backup.size > limits.MAX_RESTORE_BYTES:
            raise HTTPException(413, "备份文件超过 512 MiB 限制。")
        with tempfile.TemporaryDirectory(prefix="deepanalyze-knowledge-restore-") as directory:
            destination = Path(directory) / "backup.sqlite3"
            _copy_upload(backup, destination, limits.MAX_RESTORE_BYTES)
            try:
                restored = await run_in_threadpool(store.restore, destination)
                return {key: restored[key] for key in ("overwritten", "appended", "settings_restored")}
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            except Exception:
                LOGGER.exception("Business knowledge restore failed")
                raise HTTPException(503, "知识库暂时无法访问，请稍后重试或检查本机存储空间。") from None
    finally:
        await form.close()


async def _settings_from_request(request: Request) -> KnowledgeSettings:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(422, "请提供包含 enabled 布尔值的 JSON 设置。")
    body = b""
    async for chunk in request.stream():
        if len(body) + len(chunk) > limits.MAX_SETTINGS_BYTES:
            raise HTTPException(413, "设置请求超过大小限制。")
        body = body + chunk
    try:
        return KnowledgeSettings.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "设置只能包含 enabled 字段，且值必须为 true 或 false。") from None


@dataclass(frozen=True)
class _KnowledgeAPI:
    get_user_config_dir: Callable
    resolve_user: Callable
    rate_limit: Callable
    interpreter_factory: Optional[Callable[[dict], LLMLayoutInterpreter]] = None
    find_tables: Optional[Callable[[str, str, str, Tuple[str, ...]], list]] = None
    preview_table: Optional[Callable[[str, str, str], dict]] = None
    explore_database: Optional[Callable[[str, str], dict]] = None
    sync_database: Optional[Callable[[str, str, int, KnowledgeStore], dict]] = None
    provider_for_owner: Optional[Callable[[str], dict]] = None

    async def _account(self, request: Request) -> str:
        try:
            user = self.resolve_user(request)
            if inspect.isawaitable(user):
                user = await user
        except Exception:
            LOGGER.exception("Unable to resolve business knowledge account")
            user = None
        if not _valid_username(user):
            host = request.client.host if request.client else "unknown"
            self.rate_limit("anonymous:" + host, limits.READ_REQUESTS_PER_MINUTE)
            raise HTTPException(401, "请先登录后再访问业务知识库。")
        importing = request.url.path.rstrip("/").endswith(("/import", "/restore", "/apply", "/full-sync"))
        category = "import:" if importing else "read:"
        quota = limits.IMPORT_REQUESTS_PER_MINUTE if importing else limits.READ_REQUESTS_PER_MINUTE
        self.rate_limit(category + user, quota)
        return user

    async def _open_store(self, user: str) -> KnowledgeStore:
        def open_store():
            return KnowledgeStore(Path(self.get_user_config_dir(user)) / "business_knowledge")

        return await _safe_call(open_store)

    async def _store(self, request: Request) -> KnowledgeStore:
        return await self._open_store(await self._account(request))

    async def stats(self, request: Request):
        store = await self._store(request)
        return {"success": True, "stats": await _safe_call(store.stats)}

    async def documents(
        self, request: Request, limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0), namespace: Optional[str] = Query(None, min_length=1, max_length=100),
        status: Optional[Literal["ready", "failed", "needs_conversion"]] = Query(None),
    ):
        store = await self._store(request)
        result = await _safe_call(
            store.list_documents, limit=limit, offset=offset,
            namespace=_namespace(namespace) if namespace is not None else None, status=status,
        )
        return {"success": True, **result}

    async def search(
        self, request: Request, q: str = Query(..., min_length=1, max_length=1000),
        limit: int = Query(10, ge=1, le=50), namespace: Optional[str] = Query(None, min_length=1, max_length=100),
        scope: Literal["all", "table", "field", "meaning", "definition", "rule"] = "all",
    ):
        store = await self._store(request)
        if not q.strip():
            raise HTTPException(422, "请输入要查询的表名、字段名或业务词。")
        results = await _safe_call(
            store.search_scoped, q.strip(), scope=scope, limit=limit,
            namespace=_namespace(namespace) if namespace is not None else None,
        )
        return {"success": True, "results": results}

    async def table_record_preview(
        self, request: Request, q: str = Query(..., min_length=1, max_length=100), offset: int = Query(0, ge=0),
    ):
        store = await self._store(request)
        query = _selector(q, "数据表名查询词", 100)
        result = await _safe_call(store.preview_table_records, query, offset)
        return {"success": True, **result}

    async def table_structure_preview(
        self, request: Request, table_name: str = Query(..., min_length=1, max_length=100),
    ):
        store = await self._store(request)
        selected = _selector(table_name, "数据表名", 100)
        structure = await _safe_call(store.preview_table_structure, selected)
        if structure is None:
            raise HTTPException(404, "未找到指定数据表的已导入字段结构，请重新检索后选择。")
        return {"success": True, "structure": structure}

    async def table_options(
        self, request: Request, q: str = Query(..., min_length=1, max_length=100),
        source_id: str = Query(..., min_length=1, max_length=200),
    ):
        user = await self._account(request)
        if self.find_tables is None:
            raise HTTPException(503, "当前服务未配置数据表样例读取能力。")
        query = _selector(q, "表名查询词", 100)
        source = _selector(source_id, "数据源标识", 200)
        store = await self._open_store(user)
        hits = await _safe_call(store.search, query, limit=50)
        tables = await _table_call(self.find_tables, user, source, query, _known_table_names(hits))
        return {"success": True, "tables": list(tables)[:20]}

    async def table_preview(
        self, request: Request, table_id: str = Query(..., min_length=1, max_length=300),
        source_id: str = Query(..., min_length=1, max_length=200),
    ):
        user = await self._account(request)
        if self.preview_table is None:
            raise HTTPException(503, "当前服务未配置数据表样例读取能力。")
        preview = await _table_call(
            self.preview_table, user, _selector(source_id, "数据源标识", 200), _selector(table_id, "数据表标识", 300),
        )
        return {"success": True, "preview": _preview_payload(preview)}

    async def create_reconciliation_run(self, request: Request, body: ReconciliationRunRequest):
        user = await self._account(request)
        if self.explore_database is None:
            raise HTTPException(503, "当前服务未配置数据库探查能力。")
        source_id = _selector(body.source_id, "数据源标识", 200)
        snapshot = await _reconciliation_call(self.explore_database, user, source_id, body.sample_rows)
        if not isinstance(snapshot, Mapping):
            raise HTTPException(503, "数据库探查结果格式无效。")
        tables = snapshot.get("tables")
        if not isinstance(tables, (list, tuple)):
            raise HTTPException(503, "数据库探查结果缺少表结构。")
        store = await self._open_store(user)
        facts = await _reconciliation_call(store.schema_entries)
        report = build_reconciliation_report(
            source_id=source_id,
            source_label=str(snapshot.get("source_label") or source_id)[:300],
            live_tables=tables,
            knowledge_entries=facts,
            table_limit=int(snapshot.get("table_limit") or len(tables) or 1),
            tables_available=int(snapshot.get("tables_available") or len(tables)),
        )
        saved = await _reconciliation_call(store.create_reconciliation_run, report)
        return {"success": True, "report": saved}

    async def full_database_sync(self, request: Request, body: DatabaseFullSyncRequest):
        user = await self._account(request)
        if self.sync_database is None:
            raise HTTPException(503, "当前服务未配置全量数据库结构同步能力。")
        source_id = _selector(body.source_id, "数据源标识", 200)
        store = await self._open_store(user)
        result = await _reconciliation_call(self.sync_database, user, source_id, body.sample_rows, store)
        if not isinstance(result, Mapping):
            raise HTTPException(503, "全量数据库结构同步结果格式无效。")
        fields = ("source_id", "source_label", "tables_available", "tables_synced", "fields_synced", "sampled_tables", "empty_tables", "failed_tables", "sample_row_limit", "document_id", "complete")
        if any(field not in result for field in fields):
            raise HTTPException(503, "全量数据库结构同步结果不完整。")
        return {
            "success": True,
            "sync": {field: result[field] for field in fields} | {
                "failed_table_examples": list(result.get("failed_table_examples") or ())[:50],
            },
        }

    async def reconciliation_run(self, request: Request, run_id: str):
        identifier = _selector(run_id, "探查报告标识", 64)
        store = await self._store(request)
        report = await _reconciliation_call(store.get_reconciliation_run, identifier)
        if report is None:
            raise HTTPException(404, "未找到该探查报告，可能已被清理。")
        return {"success": True, "report": report}

    async def apply_reconciliation_run(
        self, request: Request, run_id: str, body: ReconciliationApplyRequest,
    ):
        identifier = _selector(run_id, "探查报告标识", 64)
        if (
            not body.finding_ids or len(body.finding_ids) > 20_000
            or any(not item.strip() or len(item) > 160 or any(ord(char) < 32 or ord(char) == 127 for char in item) for item in body.finding_ids)
        ):
            raise HTTPException(422, "请至少选择一项订正建议。")
        store = await self._store(request)
        result = await _reconciliation_call(store.apply_reconciliation_run, identifier, body.finding_ids)
        return {"success": True, "result": result}

    def _configured_interpreter(self, user: str, provider: dict):
        if self.provider_for_owner is None:
            return _interpreter(self.interpreter_factory, provider)

        def owned_factory(_provider):
            return self.interpreter_factory(self.provider_for_owner(user))

        return _interpreter(owned_factory if self.interpreter_factory else None, {})

    async def import_documents(self, request: Request):
        user = await self._account(request)
        store = await self._open_store(user)
        form = await _upload_form(request)
        try:
            files, paths, namespace, understanding, provider = _upload_metadata(form)
            interpreter = await run_in_threadpool(self._configured_interpreter, user, provider) if understanding != "rules" else None
            results = ()
            for file, source_path in zip(files, paths):
                result = await run_in_threadpool(
                    _ingest_upload, store, file, source_path, namespace, interpreter, understanding,
                )
                results = (*results, result)
            summary = {status: sum(result["status"] == status for result in results) for status in IMPORT_STATUSES}
            return {"success": True, "results": results, "summary": {**summary, "total": len(results)}}
        finally:
            await form.close()

    async def settings(self, request: Request):
        store = await self._store(request)
        settings = await _settings_from_request(request)
        await _safe_call(store.set_enabled, settings.enabled)
        return {"success": True, "enabled": settings.enabled}

    async def delete(self, request: Request, document_id: str):
        store = await self._store(request)
        if len(document_id) > 128:
            raise HTTPException(422, "文档标识格式无效。")
        deleted = await _safe_call(store.delete_document, document_id)
        if not deleted:
            raise HTTPException(404, "未找到该文档，可能已被删除。")
        return {"success": True}

    async def export(self, request: Request):
        store = await self._store(request)
        temporary = tempfile.TemporaryDirectory(prefix="deepanalyze-knowledge-export-")
        try:
            destination = Path(temporary.name) / "business-knowledge.sqlite3.gz"
            await _safe_call(store.backup, destination)
            return FileResponse(
                str(destination), filename="business-knowledge.sqlite3.gz", media_type="application/gzip",
                headers={"Cache-Control": "no-store"}, background=BackgroundTask(temporary.cleanup),
            )
        except Exception:
            temporary.cleanup()
            raise

    async def restore(self, request: Request):
        store = await self._store(request)
        return {"success": True, "restore": await _restore_backup(request, store)}


def create_router(
    get_user_config_dir: Callable, resolve_user: Callable,
    interpreter_factory: Optional[Callable[[dict], LLMLayoutInterpreter]] = None,
    find_tables: Optional[Callable[[str, str, str, Tuple[str, ...]], list]] = None,
    preview_table: Optional[Callable[[str, str, str], dict]] = None,
    explore_database: Optional[Callable[[str, str], dict]] = None,
    sync_database: Optional[Callable[[str, str, int, KnowledgeStore], dict]] = None,
    provider_for_owner: Optional[Callable[[str], dict]] = None,
) -> APIRouter:
    """Mount with the existing config directory callback and token resolver."""
    handlers = _KnowledgeAPI(
        get_user_config_dir, resolve_user, limits.make_rate_limiter(), interpreter_factory, find_tables, preview_table,
        explore_database, sync_database, provider_for_owner,
    )
    router = APIRouter(prefix="/api/business-knowledge", tags=["business-knowledge"])
    routes = (
        ("/stats", handlers.stats, "GET"), ("/documents", handlers.documents, "GET"),
        ("/search", handlers.search, "GET"), ("/table-record-preview", handlers.table_record_preview, "GET"),
        ("/table-record-preview/structure", handlers.table_structure_preview, "GET"),
        ("/import", handlers.import_documents, "POST"),
        ("/table-options", handlers.table_options, "GET"), ("/table-preview", handlers.table_preview, "GET"),
        ("/reconciliation/runs", handlers.create_reconciliation_run, "POST"),
        ("/reconciliation/full-sync", handlers.full_database_sync, "POST"),
        ("/reconciliation/runs/{run_id}", handlers.reconciliation_run, "GET"),
        ("/reconciliation/runs/{run_id}/apply", handlers.apply_reconciliation_run, "POST"),
        ("/settings", handlers.settings, "POST"), ("/documents/{document_id}", handlers.delete, "DELETE"),
        ("/export", handlers.export, "GET"), ("/restore", handlers.restore, "POST"),
    )
    for path, endpoint, method in routes:
        router.add_api_route(path, endpoint, methods=[method])
    return router
