"""Authenticated stateless composition with bounded model concurrency."""
import asyncio
from inspect import isawaitable
import logging
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from business_knowledge.api_limits import make_rate_limiter
from .compose import ComposeRequest, CompositionModelError, compose

LOG = logging.getLogger(__name__)
COMPOSE_HTTP_TIMEOUT = 125


def create_compose_router(resolve_user, generate_text):
    router = APIRouter()
    rate = make_rate_limiter()
    active = ()

    async def owner_for(request: Request):
        owner = resolve_user(request)
        owner = await owner if isawaitable(owner) else owner
        if not owner:
            raise HTTPException(401, '请先登录')
        rate(str(owner), 240)
        return str(owner)

    def released(task):
        nonlocal active
        active = tuple(item for item in active if item[1] is not task)
        if not task.cancelled():
            task.exception()  # Observe late failures after HTTP timeout/disconnect.

    @router.post('/compose')
    async def composition(body: ComposeRequest, owner=Depends(owner_for)):
        nonlocal active
        if any(item[0] == owner for item in active) or len(active) >= 2:
            raise HTTPException(429, '已有战法正在生成，请完成后再发起')
        rate(owner+':compose', 4)
        task = asyncio.create_task(run_in_threadpool(compose, owner, body, generate_text))
        active = (*active, (owner, task))
        task.add_done_callback(released)
        try:
            result = await asyncio.wait_for(asyncio.shield(task), COMPOSE_HTTP_TIMEOUT)
            return JSONResponse(result, headers={'Cache-Control':'no-store'})
        except asyncio.TimeoutError as exc:
            raise HTTPException(504, '战法生成超时；未保存或发布，请缩小材料后人工重试') from exc
        except CompositionModelError as exc:
            LOG.warning('Tactic composition model call failed')
            raise HTTPException(502, '模型调用失败，请检查当前账户的解析模型配置后人工重试') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    return router
