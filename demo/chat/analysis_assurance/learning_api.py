"""Authenticated, rate limited account-local learning APIs."""
from __future__ import annotations

import inspect
import logging
from typing import Callable, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from business_knowledge.api_limits import make_rate_limiter
from .learning import Candidate, Feedback, FrozenModel, LearningStore, Preference, Text

LOGGER = logging.getLogger(__name__)


class Transition(FrozenModel):
    version: int = Field(ge=1, strict=True)
    reason: Text


async def _resolve(function, *args):
    result = function(*args)
    return await result if inspect.isawaitable(result) else result


async def _operation(operation, *args):
    try:
        value = await run_in_threadpool(operation, *args)
        return {'success': True, 'data': value}
    except LookupError:
        raise HTTPException(404, '未找到此账户的记录。') from None
    except PermissionError:
        raise HTTPException(403, '当前账户没有此类知识的审核权限。') from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    except Exception:
        LOGGER.exception('Learning storage operation failed')
        raise HTTPException(503, '学习记录暂时不可用，请检查存储空间后重试。') from None


def create_learning_router(root_for_user: Callable, resolve_user: Callable, resolve_role: Callable):
    """Callbacks resolve an authenticated user from Request and its trusted role."""
    limiter = make_rate_limiter()

    async def account(request: Request):
        user = await _resolve(resolve_user, request)
        if not isinstance(user, str) or not user or any(char in user for char in ('/', '\\', '\x00')) or user in ('.', '..'):
            raise HTTPException(401, '请先登录。')
        limiter('learning:' + user, 120 if request.method == 'GET' else 40)
        return user

    router = APIRouter(prefix='/api/analysis-learning', tags=['analysis-learning'])

    async def store(user):
        root = await _resolve(root_for_user, user)
        return await run_in_threadpool(LearningStore, root)

    @router.get('/capabilities')
    async def capabilities(user: str = Depends(account)):
        role = await _resolve(resolve_role, user)
        return {'success': True, 'data': {'role': role, 'can_review_business': role in ('reviewer', 'admin'),
                                         'can_review_skills': role == 'admin'}}

    @router.get('/candidates')
    async def candidates(user: str = Depends(account)):
        return await _operation((await store(user)).list_candidates)

    @router.post('/candidates')
    async def propose(body: Candidate, user: str = Depends(account)):
        return await _operation((await store(user)).propose, body, user)

    @router.get('/candidates/{identifier}/history')
    async def history(identifier: str, user: str = Depends(account)):
        return await _operation((await store(user)).history, identifier)

    async def transition(identifier, target, body, user):
        role = await _resolve(resolve_role, user)
        return await _operation((await store(user)).transition, identifier, target, user, role, body.version, body.reason)

    @router.post('/candidates/{identifier}/validate')
    async def validate(identifier: str, body: Transition, user: str = Depends(account)):
        return await transition(identifier, 'validated', body, user)

    @router.post('/candidates/{identifier}/approve')
    async def approve(identifier: str, body: Transition, user: str = Depends(account)):
        return await transition(identifier, 'approved', body, user)

    @router.post('/candidates/{identifier}/revoke')
    async def revoke(identifier: str, body: Transition, user: str = Depends(account)):
        return await transition(identifier, 'revoked', body, user)

    @router.get('/semantic')
    async def semantic(source_id: list[str] = Query(default=[], max_length=32),
                       q: str = Query(default='', max_length=200), user: str = Depends(account)):
        return await _operation((await store(user)).approved, source_id, q)

    @router.post('/feedback')
    async def feedback(body: Feedback, user: str = Depends(account)):
        return await _operation((await store(user)).feedback, body, user)

    @router.get('/feedback')
    async def feedback_list(user: str = Depends(account)):
        return await _operation((await store(user)).list_feedback)

    @router.put('/preferences')
    async def preference(body: Preference, user: str = Depends(account)):
        return await _operation((await store(user)).set_preference, body, user)

    @router.get('/preferences')
    async def preferences(user: str = Depends(account)):
        return await _operation((await store(user)).preferences)

    @router.delete('/preferences/{key}')
    async def delete_preference(key: str, user: str = Depends(account)):
        return await _operation((await store(user)).delete_preference, key)

    return router
