"""Authenticated, bounded views over datasets belonging to the current account."""
from inspect import isawaitable
from pathlib import Path
from threading import Lock
from time import monotonic
import tempfile
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask


def _dataset_path(root: Path, value: str) -> Path:
    relative = Path(value)
    if relative.is_absolute() or '..' in relative.parts:
        raise HTTPException(400, '数据集路径不合法')
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()) or candidate.suffix.lower() != '.parquet':
        raise HTTPException(400, '请选择当前会话内的 Parquet 数据集')
    if not candidate.is_file():
        raise HTTPException(404, '数据集不存在')
    return candidate


def create_dataset_router(resolve_user, workspace_for, preview=None, export_csv=None):
    router = APIRouter(prefix='/api/datasets', tags=['datasets'])
    requests_by_owner = {}
    lock = Lock()

    async def authorized_path(request: Request, session_id: str, path: str) -> Path:
        owner = resolve_user(request)
        owner = await owner if isawaitable(owner) else owner
        if not owner:
            raise HTTPException(401, '请先登录')
        now = monotonic()
        with lock:
            recent = tuple(t for t in requests_by_owner.get(owner, ()) if now - t < 60)
            if len(recent) >= 60:
                raise HTTPException(429, '请求过于频繁，请稍后重试')
            requests_by_owner[owner] = (*recent, now)
        try:
            root = Path(workspace_for(owner, session_id))
        except ValueError as exc:
            raise HTTPException(400, '会话标识不合法') from exc
        return _dataset_path(root, path)

    @router.get('/preview')
    async def preview_route(request: Request, session_id: str, path: str):
        source = await authorized_path(request, session_id, path)
        from starlette.concurrency import run_in_threadpool
        from dataset_artifacts import preview_dataset
        try:
            result = await run_in_threadpool(preview or preview_dataset, source, max_rows=10)
        except Exception as exc:
            raise HTTPException(422, '无法读取该数据集，请检查文件完整性及本地Parquet依赖') from exc
        return {'success': True, **result, 'preview_count': len(result['rows'])}

    @router.get('/export-csv')
    async def csv_route(request: Request, session_id: str, path: str):
        source = await authorized_path(request, session_id, path)
        from starlette.concurrency import run_in_threadpool
        from dataset_artifacts import export_dataset_csv
        directory = tempfile.TemporaryDirectory(prefix='deepanalyze-csv-')
        destination = Path(directory.name) / source.with_suffix('.csv').name
        try:
            await run_in_threadpool(export_csv or export_dataset_csv, source, destination)
        except Exception as exc:
            directory.cleanup()
            raise HTTPException(422, 'CSV导出失败，请检查数据集及本地依赖') from exc
        return FileResponse(destination, filename=destination.name, media_type='text/csv',
                            background=BackgroundTask(directory.cleanup))

    return router
