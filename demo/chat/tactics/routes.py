"""Authenticated private tactic APIs. Models and paths are server-side injections."""
import asyncio
from inspect import isawaitable
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.routing import APIRoute
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from business_knowledge.api_limits import make_rate_limiter, _declared_body_error, BodyTooLarge
from .archive import export_archive, import_archive, MAX_ARCHIVE_BYTES
from .documents import add_sources, MAX_SOURCE_BYTES
from .learning import learn, validate_request
from .store import TacticsStore
from .formats import TEXT_PREVIEW_FORMATS
from .compose import MAX_COMPOSE_BODY
from .compose_routes import create_compose_router

LOG = logging.getLogger(__name__)
BODY_MAX = MAX_ARCHIVE_BYTES + 1024 * 1024


class TacticsBodyLimitMiddleware:
    def __init__(self,app):
        self.app = app

    async def __call__(self,scope,receive,send):
        path = scope.get('path','')
        if scope['type']!='http' or not any(path.startswith(p+'/') or path==p for p in ('/api/tactics','/v1/tactics')):
            return await self.app(scope,receive,send)
        maximum = (MAX_COMPOSE_BODY if path.endswith('/compose') else
                   BODY_MAX if path.endswith(('/sources','/import')) else 1024*1024)
        error = _declared_body_error(scope,maximum)
        if error:
            return await error(scope,receive,send)
        count = 0
        async def limited():
            nonlocal count
            message = await receive()
            if message['type']=='http.request':
                count += len(message.get('body',b''))
                if count>maximum:
                    raise BodyTooLarge('战法请求超过大小限制')
            return message
        try:
            await self.app(scope,limited,send)
        except BodyTooLarge:
            await JSONResponse({'detail':'战法请求超过大小限制'},status_code=413)(scope,receive,send)


class SafeRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()
        async def handler(request):
            try:
                return await original(request)
            except KeyError as exc:
                raise HTTPException(404,'战法、来源或生成任务不存在') from exc
            except ValueError as exc:
                raise HTTPException(400,str(exc)) from exc
        return handler


class NodeCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1,max_length=200)
    kind: Literal['folder','tactic'] = 'tactic'
    parent_id: str | None = None
    content: str = Field(default='',max_length=60000)
    source_ids: list[str] = Field(default_factory=list,max_length=20)


class NodeUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str | None = Field(default=None,min_length=1,max_length=200)
    parent_id: str | None = None
    content: str | None = Field(default=None,max_length=60000)
    source_ids: list[str] | None = Field(default=None,max_length=20)
    version: int | None = Field(default=None,ge=1)


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1,max_length=200)
    parent_id: str | None = None
    source_ids: list[str] = Field(min_length=1,max_length=20)
    instructions: str = Field(default='',max_length=8000)


def _source_public(source):
    return {**source,'segments':[{'anchor':s['anchor']} for s in source['segments']],
            'segment_count':len(source['segments']),
            'coverage':'仅提取文字和表格；图表、图片、批注等视觉内容未理解，请审核时对照原件。'}


def create_tactics_router(resolve_user,root_for,generate_text):
    rate = make_rate_limiter()
    active, previews = {}, {}
    router = APIRouter(prefix='/api/tactics',tags=['tactics'],route_class=SafeRoute)
    router.include_router(create_compose_router(resolve_user, generate_text))

    async def private(request: Request):
        owner = resolve_user(request)
        owner = await owner if isawaitable(owner) else owner
        if not owner:
            raise HTTPException(401,'请先登录')
        rate(owner,240)
        return str(owner),TacticsStore(root_for(owner))

    @router.get('/nodes')
    async def nodes(q: str='',auth=Depends(private)):
        return {'items':auth[1].list_nodes(q[:500])}

    @router.post('/nodes')
    async def create(body: NodeCreate,auth=Depends(private)):
        return auth[1].create(body.model_dump())

    @router.patch('/nodes/{node_id}')
    async def update(node_id: str,body: NodeUpdate,auth=Depends(private)):
        payload = body.model_dump(exclude_unset=True)
        if any(value is None for key,value in payload.items() if key!='parent_id'):
            raise ValueError('名称、内容、来源和版本不能为null')
        return auth[1].update(node_id,payload)

    @router.post('/nodes/{node_id}/publish')
    async def publish(node_id: str,auth=Depends(private)):
        return auth[1].publish(node_id)

    @router.post('/nodes/{node_id}/unpublish')
    async def unpublish(node_id: str,auth=Depends(private)):
        return auth[1].publish(node_id,False)

    @router.delete('/nodes/{node_id}')
    async def delete(node_id: str,auth=Depends(private)):
        auth[1].delete(node_id)
        return {'success':True}

    @router.get('/nodes/{node_id}/history')
    async def history(node_id: str,auth=Depends(private)):
        return {'items':[{**row['payload'],'version':row['version'],'action':row['action'],'created_at':row['created_at']} for row in auth[1].history(node_id)]}

    @router.get('/sources')
    async def sources(auth=Depends(private)):
        return {'items':[_source_public(source) for source in auth[1].sources()]}

    @router.post('/sources')
    async def upload(files: list[UploadFile]=File(...),auth=Depends(private)):
        if not 1<=len(files)<=20:
            raise ValueError('每次可上传1至20篇文章')
        rate(auth[0]+':upload',8)
        batch = ()
        try:
            for file in files:
                data = await file.read(MAX_SOURCE_BYTES+1)
                batch = (*batch,(file.filename,data))
            result = await run_in_threadpool(add_sources,auth[1],batch)
        finally:
            for file in files:
                await file.close()
        return {'items':[_source_public(source) for source in result]}

    @router.get('/sources/{source_id}/file')
    async def source_file(source_id: str,auth=Depends(private)):
        source = auth[1].source(source_id)
        return FileResponse(auth[1].source_path(source_id),filename=source['filename'],headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    @router.get('/sources/{source_id}/preview')
    async def preview(source_id: str,auth=Depends(private)):
        from office_conversion import convert_office, OfficePreviewError
        owner,store = auth
        path = store.source_path(source_id)
        if path.suffix in TEXT_PREVIEW_FORMATS:
            source = store.source(source_id)
            return JSONResponse({'preview_kind':'extracted_text','filename':source['filename'],
                                 'coverage':'提取正文预览，非原始版式；不加载脚本、外链或图片。',
                                 'segments':source['segments']},headers={'Cache-Control':'no-store'})
        if path.suffix=='.pdf':
            return FileResponse(path,media_type='application/pdf',headers={'Cache-Control':'no-store','Content-Disposition':'inline'})
        key = (owner,source_id)
        if key not in previews:
            if len(previews)>=4:
                done = next((k for k,t in previews.items() if t.done()),None)
                if done is None:
                    raise HTTPException(429,'预览队列繁忙，请稍后重试')
                previews.pop(done)
            async def render():
                try:
                    if path.suffix=='.eid':
                        from .eid_conversion import convert_eid
                        return 200,await run_in_threadpool(convert_eid,path.read_bytes())
                    pdf = await run_in_threadpool(convert_office,path)
                    return 200,pdf.read_bytes()
                except OfficePreviewError as exc:
                    return exc.status,exc.message
                except ValueError as exc:
                    return 422,str(exc)
                except Exception:
                    LOG.exception('Tactic source preview failed')
                    return 422,'原件转换失败，请下载查看'
            previews[key] = asyncio.create_task(render())
        task = previews[key]
        done,_ = await asyncio.wait({task},timeout=.1)
        if not done:
            return JSONResponse({'status':'converting','retry_after':2},status_code=202)
        status,value = task.result()
        if status!=200:
            previews.pop(key,None)
            raise HTTPException(status,value)
        return Response(value,media_type='application/pdf',headers={'Cache-Control':'no-store'})

    async def execute(owner,store,job_id,payload):
        store.job_status(job_id,'running',progress='开始完整读取文章')
        try:
            progress = lambda message:store.job_status(job_id,'running',progress=message)
            node = await run_in_threadpool(learn,store,owner,payload,generate_text,progress)
            store.job_status(job_id,'completed',node_id=node['id'],progress='已生成草稿，请审核后启用')
        except asyncio.CancelledError:
            store.job_status(job_id,'interrupted',error='服务已停止，请重试生成')
            raise
        except ValueError as exc:
            store.job_status(job_id,'failed',error=str(exc))
        except Exception:
            LOG.exception('Tactic learning failed')
            store.job_status(job_id,'failed',error='模型调用或文章处理失败，请检查解析模型配置后重试')
        finally:
            active.pop((owner,job_id),None)

    async def start(auth,payload):
        owner,store = auth
        if any(key[0]==owner for key in active) or len(active)>=2:
            raise HTTPException(429,'已有战法正在生成，请完成后再发起')
        rate(owner+':generate',8)
        validate_request(store,payload)
        job_id = store.create_job(payload)
        active[(owner,job_id)] = asyncio.create_task(execute(owner,store,job_id,payload))
        return JSONResponse({'job_id':job_id},status_code=202)

    @router.post('/generate')
    async def generate(body: GenerateRequest,auth=Depends(private)):
        return await start(auth,body.model_dump())

    @router.get('/jobs/{job_id}')
    async def job(job_id: str,auth=Depends(private)):
        owner,store = auth
        item = store.job(job_id)
        if item['status'] in ('running','queued') and (owner,job_id) not in active:
            store.job_status(job_id,'interrupted',error='服务重启中断了生成，请点击重试')
            item = store.job(job_id)
        return item

    @router.post('/jobs/{job_id}/retry')
    async def retry(job_id: str,auth=Depends(private)):
        item = auth[1].job(job_id)
        if item['status']=='completed' or (auth[0],job_id) in active:
            raise ValueError('任务已完成或仍在运行')
        return await start(auth,item['payload'])

    @router.get('/usage')
    async def usage(auth=Depends(private)):
        return {'items':auth[1].usages()}

    @router.get('/export')
    async def export(node_id: str | None=None,auth=Depends(private)):
        rate(auth[0]+':export',8)
        data = await run_in_threadpool(export_archive,auth[1],node_id)
        return Response(data,media_type='application/zip',headers={'Content-Disposition':'attachment; filename="deepanalyze-tactics.zip"','Cache-Control':'no-store'})

    @router.post('/import')
    async def restore(file: UploadFile=File(...),auth=Depends(private)):
        rate(auth[0]+':import',8)
        try:
            data = await file.read(MAX_ARCHIVE_BYTES+1)
            return await run_in_threadpool(import_archive,auth[1],data)
        finally:
            await file.close()

    return router
