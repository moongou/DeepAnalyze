"""Authenticated API for portable, per-account offline business knowledge."""

from dataclasses import dataclass
import inspect
import json
import logging
from pathlib import Path, PurePosixPath, PureWindowsPath
import tempfile
from typing import Any, Callable, Literal, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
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


LOGGER = logging.getLogger(__name__)
COPY_CHUNK_BYTES = 64 * 1024
MAX_SOURCE_PATH_LENGTH = 2048
IMPORT_STATUSES = ("imported", "updated", "unchanged", "failed", "needs_conversion")


class KnowledgeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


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
    except Exception as error:
        LOGGER.exception("Unable to initialize business knowledge layout interpreter")

        def unavailable(_system: str, _prompt: str) -> str:
            raise RuntimeError("解析模型配置不可用。") from error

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

    async def _store(self, request: Request) -> KnowledgeStore:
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
        importing = request.url.path.rstrip("/").endswith(("/import", "/restore"))
        category = "import:" if importing else "read:"
        quota = limits.IMPORT_REQUESTS_PER_MINUTE if importing else limits.READ_REQUESTS_PER_MINUTE
        self.rate_limit(category + user, quota)

        def open_store():
            return KnowledgeStore(Path(self.get_user_config_dir(user)) / "business_knowledge")

        return await _safe_call(open_store)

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
    ):
        store = await self._store(request)
        if not q.strip():
            raise HTTPException(422, "请输入要查询的表名、字段名或业务词。")
        results = await _safe_call(
            store.search, q.strip(), limit=limit,
            namespace=_namespace(namespace) if namespace is not None else None,
        )
        return {"success": True, "results": results}

    async def import_documents(self, request: Request):
        store = await self._store(request)
        form = await _upload_form(request)
        try:
            files, paths, namespace, understanding, provider = _upload_metadata(form)
            interpreter = _interpreter(self.interpreter_factory, provider) if understanding != "rules" else None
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
            destination = Path(temporary.name) / "business-knowledge.sqlite3"
            await _safe_call(store.backup, destination)
            return FileResponse(
                str(destination), filename="business-knowledge.sqlite3", media_type="application/vnd.sqlite3",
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
) -> APIRouter:
    """Mount with the existing config directory callback and token resolver."""
    handlers = _KnowledgeAPI(
        get_user_config_dir, resolve_user, limits.make_rate_limiter(), interpreter_factory,
    )
    router = APIRouter(prefix="/api/business-knowledge", tags=["business-knowledge"])
    routes = (
        ("/stats", handlers.stats, "GET"), ("/documents", handlers.documents, "GET"),
        ("/search", handlers.search, "GET"), ("/import", handlers.import_documents, "POST"),
        ("/settings", handlers.settings, "POST"), ("/documents/{document_id}", handlers.delete, "DELETE"),
        ("/export", handlers.export, "GET"), ("/restore", handlers.restore, "POST"),
    )
    for path, endpoint, method in routes:
        router.add_api_route(path, endpoint, methods=[method])
    return router
