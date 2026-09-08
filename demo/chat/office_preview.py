"""Authenticated Office preview; all source paths belong to the token owner."""
from inspect import isawaitable
from pathlib import Path
from threading import Lock
from time import monotonic
import logging
import asyncio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, JSONResponse
from starlette.concurrency import run_in_threadpool
from office_conversion import convert_office, OfficePreviewError

EXTENSIONS = {'.doc','.docx','.ppt','.pptx','.xls','.xlsx','.odt','.odp','.ods','.rtf'}
LOG = logging.getLogger(__name__)


def _source(root, value):
    path = Path(value)
    if path.is_absolute() or '..' in path.parts or path.suffix.lower() not in EXTENSIONS:
        raise HTTPException(400,'请选择当前会话中的Office文件')
    source = (root/path).resolve()
    if not source.is_relative_to(root.resolve()):
        raise HTTPException(400,'文件路径不合法')
    if not source.is_file():
        raise HTTPException(404,'文件不存在，请刷新文件列表')
    return source


def create_office_router(resolve_user, workspace_for, convert=None):
    router = APIRouter(prefix='/api/office',tags=['office-preview'])
    recent, lock, jobs = {}, Lock(), {}

    @router.get('/preview')
    async def preview(request: Request, session_id: str, path: str):
        owner = resolve_user(request)
        owner = await owner if isawaitable(owner) else owner
        if not owner:
            raise HTTPException(401,'请先登录')
        with lock:
            now = monotonic()
            times = tuple(t for t in recent.get(owner,()) if now-t<60)
            if len(times)>=120:
                raise HTTPException(429,'预览请求过于频繁，请稍后重试')
            recent[owner] = (*times,now)
        try:
            root = Path(workspace_for(owner,session_id))
        except ValueError as exc:
            raise HTTPException(400,'会话标识不合法') from exc
        source = _source(root,path)
        def render():
            try:
                pdf = (convert or convert_office)(source)
                return 200, pdf.read_bytes()
            except OfficePreviewError as exc:
                return exc.status, exc.message
            except Exception:
                LOG.exception('Office preview conversion failed')
                return 422, '无法转换此文件，请检查文件完整性或下载原文件查看'
        info = source.stat()
        key = (owner, str(source), info.st_mtime_ns, info.st_ctime_ns, info.st_size)
        if key not in jobs:
            if len(jobs) >= 4:
                finished = next((old for old,task in jobs.items() if task.done()),None)
                if finished is None:
                    raise HTTPException(429,'预览队列繁忙，请稍后重试')
                del jobs[finished]
            jobs[key] = asyncio.create_task(run_in_threadpool(render))
        task = jobs[key]
        done, _ = await asyncio.wait({task}, timeout=.1)
        if not done:
            return JSONResponse({'status':'converting','retry_after':2},status_code=202,headers={'Cache-Control':'no-store'})
        status, content = task.result()
        if status != 200:
            jobs.pop(key, None)
            raise HTTPException(status, content)
        return Response(content,media_type='application/pdf',headers={
            'Cache-Control':'no-store','Content-Disposition':'inline; filename="preview.pdf"',
            'X-Content-Type-Options':'nosniff'})

    return router
