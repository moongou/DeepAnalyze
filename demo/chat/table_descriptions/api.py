"""表描述的认证接口：账户只从令牌解析；只接收上传文件、粘贴文本和编辑内容，不接收连接配置或 SQL。"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from business_knowledge.api_limits import make_rate_limiter
from business_knowledge.identity import valid_username

from . import extract
from .service import OrganizeBusy, OrganizeService
from .store import STATUSES, DescriptionStore

LOG = logging.getLogger(__name__)
READ_CHUNK = 64 * 1024
MAX_FILES_PER_BATCH = 20
MAX_EXPORT_BYTES = 32 * 1024 * 1024
MAX_QUERY_CHARS = 200
LINK_FILTERS = ("", "linked", "unlinked")


class FieldIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: StrictStr = Field(min_length=1, max_length=extract.MAX_NAME_CHARS)
    meaning: str = Field(default="", max_length=extract.FIELD_LIMITS["meaning"])
    codes: str = Field(default="", max_length=extract.FIELD_LIMITS["codes"])


class ContentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: StrictStr = Field(min_length=1, max_length=extract.MAX_NAME_CHARS)
    business_name: str = Field(default="", max_length=extract.TEXT_LIMITS["business_name"])
    aliases: list[StrictStr] = Field(default_factory=list, max_length=extract.MAX_ALIASES)
    summary: str = Field(default="", max_length=extract.TEXT_LIMITS["summary"])
    grain: str = Field(default="", max_length=extract.TEXT_LIMITS["grain"])
    caliber: str = Field(default="", max_length=extract.TEXT_LIMITS["caliber"])
    caveats: str = Field(default="", max_length=extract.TEXT_LIMITS["caveats"])
    fields: list[FieldIn] = Field(default_factory=list, max_length=extract.MAX_FIELDS_PER_TABLE)


class TextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=120)
    text: str = Field(min_length=1, max_length=extract.MAX_TEXT_CHARS * 2)


class OrganizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: list[StrictStr] = Field(min_length=1, max_length=MAX_FILES_PER_BATCH)


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: StrictStr


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: StrictStr = Field(min_length=1, max_length=256)
    physical: StrictStr = Field(min_length=1, max_length=256)


class UnlinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: StrictStr = Field(min_length=1, max_length=256)


class VersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt = Field(ge=1)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    confirmed_only: StrictBool


def _text_title(value: str) -> str:
    title = "".join(char for char in str(value or "").strip() if ord(char) >= 32 and ord(char) != 127 and char not in "/\\:*?\"<>|")
    return (title or "粘贴文本")[:80]


def _unique_filename(store: DescriptionStore, filename: str) -> str:
    taken = {str(item.get("filename") or "") for item in store.documents()}
    stem, suffix, number = filename[:-4], filename[-4:], 2
    while filename in taken:
        filename = f"{stem[:70]}（{number}）{suffix}"
        number += 1
    return filename


async def _upload_form(request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(415, "请使用 multipart/form-data 上传文件。")
    try:
        return await request.form(max_files=MAX_FILES_PER_BATCH, max_fields=2, max_part_size=64 * 1024)
    except StarletteHTTPException as exc:
        if "Too many files" in str(exc.detail):
            raise HTTPException(413, f"一批最多上传 {MAX_FILES_PER_BATCH} 个文件。") from None
        raise HTTPException(413, "上传请求超过限制，请减少本批文件数量或大小。") from None
    except Exception:
        raise HTTPException(400, "上传表单无效，请重新选择文件。") from None


async def _read_upload(upload: UploadFile) -> bytes:
    data = bytearray()
    await upload.seek(0)
    while True:
        chunk = await upload.read(READ_CHUNK)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > extract.MAX_FILE_BYTES:
            raise extract.DocumentError("单个文件不超过 25 MB，请拆分后上传。")
    return bytes(data)


class _TableDescriptionAPI:
    def __init__(
        self, config_root_for: Callable[[str], Any], resolve_user: Callable, service: OrganizeService,
        link_resolver: Callable[[str, Sequence[str]], Mapping[str, list[dict[str, str]]]],
        validate_link: Callable[[str, str, str], None], model_name: Callable[[str], str], rate: Callable[[str, int], None],
        source_label: Optional[Callable[[str, str], str]] = None,
    ):
        self.config_root_for = config_root_for
        self.resolve_user = resolve_user
        self.service = service
        self.link_resolver = link_resolver
        self.validate_link = validate_link
        self.model_name = model_name
        self.rate = rate
        self.source_label = source_label

    async def _owner(self, request: Request, quota: str = "read", limit: int = 240) -> str:
        owner = request.state.table_descriptions_owner  # 由路由级的认证依赖写入
        self.rate(f"{owner}:{quota}", limit)
        return str(owner)

    def _store(self, owner: str) -> DescriptionStore:
        return DescriptionStore(Path(self.config_root_for(owner)) / "table_descriptions")

    @staticmethod
    async def _call(operation: Callable, *args: Any) -> Any:
        try:
            return await run_in_threadpool(operation, *args)
        except OrganizeBusy as error:
            raise HTTPException(409, str(error)) from None
        except KeyError:
            raise HTTPException(404, "没有找到这条表描述或资料，可能已被删除。") from None
        except (ValueError, extract.DocumentError) as error:
            raise HTTPException(422, str(error)[:240] or "请求内容无效。") from None
        except Exception:
            LOG.exception("Table description operation failed")
            raise HTTPException(503, "表描述暂时无法访问，请稍后重试或检查本机存储空间。") from None

    def _links(self, owner: str, items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """关联 = 与已保存数据源的物理表严格同名（自动），或人工指定（以人工为准）。"""
        auto = self.link_resolver(owner, [str(item.get("norm") or "") for item in items]) or {}
        results = []
        labels: dict[str, str] = {}
        for item in items:
            links = {
                str(match["source_id"]): {"source_id": str(match["source_id"]), "physical": str(match["physical"]),
                                          "label": str(match.get("label") or ""), "manual": False}
                for match in auto.get(str(item.get("norm") or ""), [])
            }
            for binding in item.get("bindings") or ():
                source_id = str(binding.get("source_id") or "")
                previous = links.get(source_id)
                if previous is None and source_id not in labels:
                    # 人工关联的数据源没有自动关联可借用名称，单独取一次显示名称（标识本身可能带凭据样的片段，不直接展示）。
                    try:
                        labels[source_id] = str(self.source_label(owner, source_id) or source_id) if self.source_label else source_id
                    except Exception:
                        labels[source_id] = source_id
                links[source_id] = {
                    "source_id": source_id, "physical": str(binding.get("physical") or ""),
                    "label": previous["label"] if previous else labels[source_id], "manual": True,
                }
            results.append({**item, "links": sorted(links.values(), key=lambda link: (link["label"], link["physical"])),
                            "linked": bool(links)})
        return results

    # ---- 总览 ----

    async def stats(self, request: Request):
        owner = await self._owner(request)
        store = self._store(owner)
        stats = await self._call(store.stats)
        model = await self._call(self.model_name, owner)
        job = await self._call(store.latest_job)
        return {
            "success": True, "stats": stats, "model": str(model or ""),
            "formats": list(extract.SUPPORTED_SUFFIXES),
            "limits": {"file_bytes": extract.MAX_FILE_BYTES, "text_chars": extract.MAX_TEXT_CHARS,
                       "files_per_batch": MAX_FILES_PER_BATCH, "chunk_chars": extract.DEFAULT_CHUNK_CHARS},
            "job": job,
        }

    # ---- 资料 ----

    async def upload(self, request: Request):
        owner = await self._owner(request, "write", 120)
        store = self._store(owner)
        form = await _upload_form(request)
        try:
            uploads = form.getlist("files")
            if not uploads or any(not isinstance(upload, UploadFile) for upload in uploads):
                raise HTTPException(422, "请选择要上传的资料文件。")
            if len(uploads) > MAX_FILES_PER_BATCH:
                raise HTTPException(413, f"一批最多上传 {MAX_FILES_PER_BATCH} 个文件。")
            results = []
            for upload in uploads:
                filename = Path(str(upload.filename or "").replace("\\", "/")).name[:240]
                try:
                    data = await _read_upload(upload)
                    document = await self._call(store.import_document, filename, data)
                    results.append({"filename": document["filename"], "ok": True, **document})
                except HTTPException as error:
                    results.append({"filename": filename, "ok": False, "error": str(error.detail)})
                except Exception:
                    LOG.exception("Table description upload failed: %s", filename)
                    results.append({"filename": filename, "ok": False, "error": "保存文件失败，请检查文件名和本机存储空间。"})
            return {"success": True, "results": results,
                    "summary": {"total": len(results), "ok": sum(1 for item in results if item["ok"]),
                                "failed": sum(1 for item in results if not item["ok"])}}
        finally:
            await form.close()

    async def paste(self, body: TextIn, request: Request):
        owner = await self._owner(request, "write", 120)
        store = self._store(owner)
        filename = await self._call(_unique_filename, store, f"{_text_title(body.title)}.txt")
        document = await self._call(store.import_document, filename, body.text.strip().encode("utf-8"))
        return {"success": True, "document": document}

    async def documents(self, request: Request):
        owner = await self._owner(request)
        documents = await self._call(self._store(owner).documents)
        return {"success": True, "documents": documents}

    async def delete_document(self, document_id: str, request: Request):
        owner = await self._owner(request, "write", 120)
        deleted = await self._call(self._store(owner).delete_document, document_id)
        if not deleted:
            raise HTTPException(404, "没有找到这份资料，可能已被删除。")
        return {"success": True}

    # ---- 整理 ----

    async def organize(self, body: OrganizeIn, request: Request):
        owner = await self._owner(request, "organize", 10)
        job = await self._call(self.service.start, owner, body.document_ids)
        return {"success": True, "job": job}

    async def latest_job(self, request: Request):
        owner = await self._owner(request)
        return {"success": True, "job": await self._call(self._store(owner).latest_job)}

    async def job(self, job_id: str, request: Request):
        owner = await self._owner(request)
        job = await self._call(self._store(owner).job, job_id)
        if job is None:
            raise HTTPException(404, "没有找到这次整理任务。")
        return {"success": True, "job": job}

    async def cancel_job(self, job_id: str, request: Request):
        owner = await self._owner(request, "write", 120)
        job = await self._call(self.service.cancel, owner, job_id)
        return {"success": True, "job": job}

    # ---- 表描述 ----

    async def list_tables(self, request: Request, q: str = "", status: str = "", link: str = "", offset: int = 0, limit: int = 50):
        owner = await self._owner(request)
        store = self._store(owner)
        if status not in ("", *STATUSES) or link not in LINK_FILTERS:
            raise HTTPException(422, "筛选条件无效。")
        offset, limit = max(0, offset), max(1, min(limit, 200))
        page = await self._call(store._list_tables, q[:MAX_QUERY_CHARS], status, 0, 100000)
        items = await run_in_threadpool(self._links, owner, page["items"])
        if link:
            items = [item for item in items if item["linked"] == (link == "linked")]
        return {"success": True, "total": len(items), "items": items[offset:offset + limit], "offset": offset, "limit": limit}

    async def get_table(self, table_id: str, request: Request):
        owner = await self._owner(request)
        table = await self._call(self._store(owner).get_table, table_id)
        if table is None:
            raise HTTPException(404, "没有找到这条表描述，可能已被删除。")
        return {"success": True, "table": (await run_in_threadpool(self._links, owner, [table]))[0]}

    async def create_table(self, body: ContentIn, request: Request):
        owner = await self._owner(request, "write", 120)
        table = await self._call(self._store(owner).create_table, body.model_dump())
        return {"success": True, "table": (await run_in_threadpool(self._links, owner, [table]))[0]}

    async def update_table(self, table_id: str, body: ContentIn, request: Request):
        owner = await self._owner(request, "write", 120)
        table = await self._call(self._store(owner).update_table, table_id, body.model_dump())
        return {"success": True, "table": (await run_in_threadpool(self._links, owner, [table]))[0]}

    async def delete_table(self, table_id: str, request: Request):
        owner = await self._owner(request, "write", 120)
        deleted = await self._call(self._store(owner).delete_table, table_id)
        if not deleted:
            raise HTTPException(404, "没有找到这条表描述，可能已被删除。")
        return {"success": True}

    async def set_status(self, table_id: str, body: StatusIn, request: Request):
        owner = await self._owner(request, "write", 120)
        table = await self._call(self._store(owner).set_status, table_id, body.status)
        return {"success": True, "table": (await run_in_threadpool(self._links, owner, [table]))[0]}

    async def link(self, table_id: str, body: LinkIn, request: Request):
        owner = await self._owner(request, "write", 120)
        await self._call(self.validate_link, owner, body.source_id, body.physical)
        table = await self._call(self._store(owner).link, table_id, body.source_id, body.physical)
        return {"success": True, "bindings": table}

    async def unlink(self, table_id: str, body: UnlinkIn, request: Request):
        owner = await self._owner(request, "write", 120)
        bindings = await self._call(self._store(owner).unlink, table_id, body.source_id)
        return {"success": True, "bindings": bindings}

    async def restore(self, table_id: str, body: VersionIn, request: Request):
        owner = await self._owner(request, "write", 120)
        table = await self._call(self._store(owner).restore, table_id, body.version)
        return {"success": True, "table": (await run_in_threadpool(self._links, owner, [table]))[0]}

    # ---- 设置、导出、导入 ----

    async def settings(self, body: SettingsIn, request: Request):
        owner = await self._owner(request, "write", 120)
        store = self._store(owner)
        await self._call(store.set_enabled, body.enabled)
        await self._call(store.set_confirmed_only, body.confirmed_only)
        return {"success": True, "enabled": body.enabled, "confirmed_only": body.confirmed_only}

    async def export(self, request: Request):
        owner = await self._owner(request)
        payload = await self._call(self._store(owner).export)
        return {"success": True, "export": payload}

    async def restore_export(self, request: Request):
        owner = await self._owner(request, "write", 120)
        raw = await request.body()
        if len(raw) > MAX_EXPORT_BYTES:
            raise HTTPException(413, "导入文件超过 32 MB。")
        try:
            payload = json.loads(raw)
        except ValueError:
            raise HTTPException(422, "导入文件不是有效的 JSON。") from None
        if not isinstance(payload, Mapping):
            raise HTTPException(422, "导入文件内容无效。")
        return {"success": True, "result": await self._call(self._store(owner).restore_export, payload)}


def create_router(
    config_root_for: Callable[[str], Any], resolve_user: Callable, service: OrganizeService,
    link_resolver: Callable[[str, Sequence[str]], Mapping[str, list[dict[str, str]]]],
    validate_link: Callable[[str, str, str], None], model_name: Callable[[str], str],
    source_label: Optional[Callable[[str, str], str]] = None,
) -> APIRouter:
    """挂载时给出账户配置目录、令牌解析、整理服务、关联计算、关联校验和模型名；``source_label`` 给人工关联的数据源取显示名称。"""
    handlers = _TableDescriptionAPI(
        config_root_for, resolve_user, service, link_resolver, validate_link, model_name, make_rate_limiter(),
        source_label,
    )

    async def authenticated(request: Request) -> str:
        """先认证、再校验请求体：没有令牌的请求一律 401，账户只从令牌解析。"""
        owner = resolve_user(request)
        owner = await owner if hasattr(owner, "__await__") else owner
        if not valid_username(owner):
            raise HTTPException(401, "请先登录。")
        request.state.table_descriptions_owner = str(owner)
        return str(owner)

    router = APIRouter(prefix="/api/table-descriptions", tags=["table-descriptions"], dependencies=[Depends(authenticated)])
    routes = (
        ("/stats", handlers.stats, "GET"), ("/documents", handlers.upload, "POST"),
        ("/documents/text", handlers.paste, "POST"), ("/documents", handlers.documents, "GET"),
        ("/documents/{document_id}", handlers.delete_document, "DELETE"),
        ("/organize", handlers.organize, "POST"), ("/jobs/latest", handlers.latest_job, "GET"),
        ("/jobs/{job_id}", handlers.job, "GET"), ("/jobs/{job_id}/cancel", handlers.cancel_job, "POST"),
        ("/tables", handlers.list_tables, "GET"), ("/tables", handlers.create_table, "POST"),
        ("/tables/{table_id}", handlers.get_table, "GET"), ("/tables/{table_id}", handlers.update_table, "PATCH"),
        ("/tables/{table_id}", handlers.delete_table, "DELETE"), ("/tables/{table_id}/status", handlers.set_status, "POST"),
        ("/tables/{table_id}/link", handlers.link, "POST"), ("/tables/{table_id}/unlink", handlers.unlink, "POST"),
        ("/tables/{table_id}/restore", handlers.restore, "POST"),
        ("/settings", handlers.settings, "POST"), ("/export", handlers.export, "GET"),
        ("/import", handlers.restore_export, "POST"),
    )
    for path, endpoint, method in routes:
        router.add_api_route(path, endpoint, methods=[method])
    return router
