"""Private task progress and bounded display-only Python formatting."""
import asyncio
import inspect
import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.concurrency import run_in_threadpool

from business_knowledge.api_limits import make_rate_limiter

MAX_FORMAT_BODY_BYTES = 512 * 1024
LOG = logging.getLogger(__name__)


class FormatRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    code: str
    language: str = 'python'


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    session_id: str
    run_id: str


async def _format_body(request):
    body = b''
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_FORMAT_BODY_BYTES:
            raise HTTPException(413, '代码过长，请分段查看。')
        body += chunk
    try:
        parsed = FormatRequest.model_validate(json.loads(body))
        parsed.code.encode('utf-8')
        if parsed.language not in ('python', 'py'):
            raise ValueError('language')
        return parsed
    except (ValueError, UnicodeError, ValidationError) as exc:
        raise HTTPException(422, '请提交有效的 Python 代码文本。') from exc


def create_analysis_execution_router(resolve_user, ledger_store, *, formatter=None):
    router = APIRouter()
    rate = make_rate_limiter()
    active = ()

    async def owner_for(request: Request):
        owner = resolve_user(request)
        owner = await owner if inspect.isawaitable(owner) else owner
        if not owner:
            raise HTTPException(401, '请先登录。')
        return str(owner)

    @router.get('/v1/task-execution')
    @router.get('/api/task-execution')
    async def progress(request: Request, owner=Depends(owner_for)):
        rate(owner + ':tasks', 120)
        session = request.query_params.get('session_id', '')
        if (set(request.query_params) != {'session_id'}
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', session)):
            raise HTTPException(400, '会话标识无效。')
        try:
            ledger = await run_in_threadpool(ledger_store.load, owner, session)
        except (OSError, ValueError):
            LOG.exception('Task ledger could not be read')
            raise HTTPException(503, '任务进度暂不可用，请稍后刷新。') from None
        return JSONResponse({'ledger': ledger}, headers={'Cache-Control': 'no-store'})

    def released(task):
        nonlocal active
        active = tuple(item for item in active if item[1] is not task)
        if not task.cancelled():
            task.exception()

    @router.post('/v1/task-execution/cancel')
    @router.post('/api/task-execution/cancel')
    async def cancel(request: Request, owner=Depends(owner_for)):
        from task_execution import cancel_ledger
        rate(owner + ':cancel', 30)
        body = b''
        async for chunk in request.stream():
            body += chunk
            if len(body) > 4096:
                raise HTTPException(413, '取消请求过长。')
        try:
            value = CancelRequest.model_validate(json.loads(body))
        except (ValueError, UnicodeError):
            raise HTTPException(422, '取消请求无效。') from None
        try:
            ledger = await run_in_threadpool(ledger_store.update, owner, value.session_id,
                value.run_id, lambda old: cancel_ledger(old, '用户已停止本次分析', run_id=value.run_id))
        except ValueError:
            raise HTTPException(409, '该运行已结束或被后续运行替代。') from None
        except OSError:
            LOG.exception('Task cancellation could not be saved')
            raise HTTPException(503, '停止状态暂未保存，请稍后刷新任务状态。') from None
        return JSONResponse({'ledger': ledger}, headers={'Cache-Control': 'no-store'})

    @router.post('/v1/code/format')
    @router.post('/api/code/format')
    async def format_code(request: Request, owner=Depends(owner_for)):
        nonlocal active
        rate(owner + ':format', 60)
        body = await _format_body(request)
        if any(item[0] == owner for item in active) or len(active) >= 2:
            raise HTTPException(429, '代码排版处理中，请稍后重试。')
        from python_readability import format_python_for_display
        operation = formatter or format_python_for_display
        task = asyncio.create_task(run_in_threadpool(operation, body.code))
        active = (*active, (owner, task))
        task.add_done_callback(released)
        result = await asyncio.shield(task)
        LOG.info('Python display formatting: status=%s version=%s original_hash=%s formatted_hash=%s',
                 result.get('status'), result.get('formatter_version'),
                 result.get('original_hash'), result.get('formatted_hash'))
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    return router
