"""Authenticated browse and rebuild endpoints; clients never submit schema facts."""
import inspect
import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from business_knowledge.api_limits import make_rate_limiter
from business_knowledge.identity import valid_username
from confirmed_dictionary import SEARCH_COLUMNS, SearchField, SearchMatch
from confirmed_dictionary_sources import available_snapshots, ensure_dictionary

LOGGER = logging.getLogger(__name__)


class RebuildBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: str = Field(min_length=1, max_length=200)


def create_router(root_for_user, resolve_user):
    router = APIRouter(prefix='/api/confirmed-dictionary', tags=['confirmed-dictionary'])
    rate_limit = make_rate_limiter()

    async def account(request):
        owner = resolve_user(request)
        owner = await owner if inspect.isawaitable(owner) else owner
        if not valid_username(owner):
            raise HTTPException(401, '请先登录后再访问已确认数据字典。')
        rate_limit(owner, 240)
        return Path(root_for_user(owner))

    async def operation(function, *args, **kwargs):
        try:
            return await run_in_threadpool(function, *args, **kwargs)
        except LookupError:
            raise HTTPException(404, '此数据源尚无可用物理结构，请刷新当前可用数据知识或完成全量结构同步。') from None
        except ValueError as error:
            raise HTTPException(422, str(error)[:200]) from None
        except Exception:
            LOGGER.exception('Confirmed dictionary operation failed')
            raise HTTPException(503, '字典暂时无法访问，请重试并检查本机知识库和存储空间。') from None

    @router.get('/sources')
    async def sources(request: Request):
        root = await account(request)
        snapshots = await operation(available_snapshots, root)
        return {'success': True, 'sources': [
            {**{key: item.get(key, '') for key in ('source_id', 'source_label', 'refreshed_at')},
             'table_count': len(item['tables']), 'column_count': sum(len(table.get('columns', ())) for table in item['tables'])}
            for item in snapshots], 'search_fields': ['all', *SEARCH_COLUMNS]}

    @router.post('/rebuild')
    async def rebuild(body: RebuildBody, request: Request):
        root = await account(request)
        rate_limit('rebuild:' + str(root), 12)
        store, selected = await operation(ensure_dictionary, root, body.source_id, True)
        result = await operation(store.tables, body.source_id, limit=1)
        return {'success': True, 'source': result['source'], 'revision': result['source']['revision']}

    @router.get('/tables')
    async def tables(request: Request, source_id: str = Query(min_length=1, max_length=200),
                     q: str = Query('', max_length=300), field: SearchField = 'all', match: SearchMatch = 'contains',
                     offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
        root = await account(request)
        store, _ = await operation(ensure_dictionary, root, source_id)
        return await operation(store.tables, source_id, q, field, match, offset, limit)

    @router.get('/fields')
    async def fields(request: Request, source_id: str = Query(min_length=1, max_length=200),
                     table_name: str = Query(min_length=1, max_length=1000),
                     q: str = Query('', max_length=300), field: SearchField = 'all', match: SearchMatch = 'contains',
                     offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
        root = await account(request)
        store, _ = await operation(ensure_dictionary, root, source_id)
        return await operation(store.fields, source_id, table_name, q, field, match, offset, limit)

    return router
