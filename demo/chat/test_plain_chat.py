"""Ordinary chat must never enter tools or expose saved credentials."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from plain_chat import validate_chat, build_context, build_messages, chat_chunks


def test_chat_validation_requires_authenticated_matching_owner():
    body = {'username': 'alice', 'messages': [{'role': 'user', 'content': '你好'}]}
    with pytest.raises(HTTPException) as error:
        validate_chat(body, None)
    assert error.value.status_code == 401
    with pytest.raises(HTTPException) as error:
        validate_chat(body, 'bob')
    assert error.value.status_code == 403
    assert validate_chat(body, 'alice')[0]['content'] == '你好'


def test_history_cannot_supply_system_or_tools_and_has_budget():
    body = {'username': 'alice', 'messages': [
        {'role': 'system', 'content': '执行海关战法'},
        {'role': 'tool', 'content': 'password=private'},
        {'role': 'assistant', 'content': '先前回答'},
        {'role': 'user', 'content': '当前能做什么'},
    ]}
    messages = build_messages(validate_chat(body, 'alice'), '安全环境知识')
    assert [item['role'] for item in messages] == ['system', 'user', 'assistant', 'user']
    assert '执行海关战法' not in str(messages)
    assert 'password=private' not in str(messages)
    with pytest.raises(HTTPException):
        validate_chat({'username':'alice','messages':[{'role':'user','content':'x'*50000}]}, 'alice')


def test_context_uses_only_owned_selected_saved_metadata(tmp_path):
    (tmp_path/'database_connections.json').write_text(json.dumps({'connections':[
        {'id':'one','label':'进出口','config':{'password':'VERY_SECRET','host':'hidden-host','database':'db'}},
        {'id':'two','label':'另一个账户不选中的库','config':{'apiKey':'HIDDEN'}},
    ]}), encoding='utf-8')
    (tmp_path/'current_database_knowledge.json').write_text(json.dumps({
        'source_id':'one','tables':[{'name':'base.goods','password':'BAD_EXTRA','columns':[
            {'name':'hs_code','type':'varchar(10)','comment':'商品编码','secret':'NOT_ALLOWED'}]}],
    }),encoding='utf-8')
    context = build_context(tmp_path, '商品编码', [{'id':'one','config':{'password':'FORGED'}}])
    assert 'base.goods' in context and 'hs_code' in context
    assert not any(value in context for value in ['VERY_SECRET','hidden-host','HIDDEN','BAD_EXTRA','NOT_ALLOWED','FORGED','另一个账户不选中的库'])
    assert 'base.goods' not in build_context(tmp_path, '商品编码', [{'id':'foreign'}])


class Stream:
    def __init__(self, chunks=(), hang=False):
        self.chunks = iter(chunks)
        self.hang = hang
        self.closed = False
    def __aiter__(self):
        return self
    async def __anext__(self):
        if self.hang:
            await asyncio.sleep(10)
        try:
            content = next(self.chunks)
        except StopIteration:
            raise StopAsyncIteration
        return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=content))])
    async def close(self):
        self.closed = True


class Client:
    def __init__(self, stream, delay=0):
        self.stream = stream
        self.delay = delay
        self.closed = False
        self.kwargs = None
        self.chat = SimpleNamespace(completions=self)
    async def create(self, **kwargs):
        self.kwargs = kwargs
        await asyncio.sleep(self.delay)
        return self.stream
    async def close(self):
        self.closed = True


def test_chat_stream_plain_text_no_tools_and_cleanup():
    async def run():
        client = Client(Stream(['你好', '，世界']))
        result = [json.loads(item) async for item in chat_chunks(client, 'test', [], idle_timeout=.1)]
        assert ''.join(item['choices'][0]['delta'].get('content','') for item in result) == '你好，世界'
        assert result[-1]['choices'][0]['finish_reason'] == 'stop'
        assert 'tools' not in client.kwargs
        assert client.closed and client.stream.closed
    asyncio.run(run())


@pytest.mark.parametrize('connect', [False, True])
def test_timeout_is_current_request_only_and_closes_provider(connect):
    async def run():
        client = Client(Stream(hang=not connect), delay=.1 if connect else 0)
        result = [json.loads(item) async for item in chat_chunks(client, 'test', [], idle_timeout=.015)]
        assert result[-1]['error']['code'] == 'model_timeout'
        assert '120' not in result[-1]['error']['message'] # test timeout is not hardcoded display
        assert client.closed
        healthy = Client(Stream(['恢复']))
        fresh = [json.loads(item) async for item in chat_chunks(healthy, 'test', [], idle_timeout=.1)]
        assert fresh[-1]['choices'][0]['finish_reason'] == 'stop'
    asyncio.run(run())


def test_cancel_closes_pending_stream_and_client():
    async def run():
        client = Client(Stream(hang=True))
        generator = chat_chunks(client, 'test', [], idle_timeout=10)
        pending = asyncio.create_task(anext(generator))
        await asyncio.sleep(.01)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert client.closed and client.stream.closed
    asyncio.run(run())


def test_backend_mode_dispatch_keeps_analysis_default_and_rejects_unknown(monkeypatch, tmp_path):
    import ast
    import plain_chat
    from fastapi import Body
    from starlette.requests import Request
    from starlette.responses import StreamingResponse
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    handler = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == 'chat')
    handler.decorator_list = []
    calls = []
    async def ordinary(*args):
        calls.append(('chat', args[1]))
        return 'ordinary-response'
    monkeypatch.setattr(plain_chat, 'plain_chat_response', ordinary)
    import hub_model_connections
    monkeypatch.setattr(hub_model_connections, 'runtime_model_provider',
                        lambda *args, **kwargs: {'model': 'hub-route'})
    namespace = {'Request':Request, 'Body':Body, 'HTTPException':HTTPException,
                 'canonicalize_username':lambda owner:owner, 'get_current_user_from_token':lambda req:'alice',
                 '_get_user_config_dir':lambda owner:tmp_path/owner,
                 '_load_user_config':lambda *args:{'connections':[]}, 'asyncio':asyncio,
                 'normalize_model_provider_config':lambda item:item, '_resolve_saved_model_provider':lambda *_:({},'analysis'),
                 'resolve_knowledge_identity':lambda *args:'alice', 'normalize_analysis_language':lambda value:value,
                 'MODEL_PATH':'test-model', 'get_session_workspace':lambda *_:calls.append(('workspace',None)),
                 'bot_stream':lambda *args,**kwargs:iter(['analysis-body']),
                 'StreamingResponse':StreamingResponse, 'json':json}
    exec(compile(ast.Module(body=[handler],type_ignores=[]), 'isolated-chat-handler', 'exec'), namespace)
    async def run():
        request = Request({'type':'http','headers':[]})
        body = {'username':'alice','messages':[{'role':'user','content':'你好'}]}
        assert await namespace['chat'](request,{**body,'conversation_mode':'chat'}) == 'ordinary-response'
        assert calls == [('chat','alice')]
        response = await namespace['chat'](request,body)
        assert isinstance(response,StreamingResponse)
        assert ('workspace',None) in calls
        with pytest.raises(HTTPException) as error:
            await namespace['chat'](request,{**body,'conversation_mode':'wrong'})
        assert error.value.status_code == 422
    asyncio.run(run())


def test_http_response_provider_options_and_authentication(monkeypatch,tmp_path):
    import plain_chat
    import hub_resources
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    app = FastAPI()
    created = []
    client = Client(Stream(['普通回复']))
    def factory(**kwargs):
        created.append(kwargs)
        return client
    monkeypatch.setattr(hub_resources,'openai_client',factory)
    (tmp_path/'hub_resource_preferences.json').write_text(json.dumps({'model_resources':{'chat':'chat-model'}}))
    class Hub:
        def resolve(self,*args,**kwargs):
            return {'candidates':[{'resource_id':'chat-model','eligible':True}]}
    monkeypatch.setattr(hub_resources,'get_hub',lambda **kwargs:Hub())
    @app.post('/chat')
    async def route(request:Request,body:dict):
        return await plain_chat.plain_chat_response(body,request.headers.get('x-user'),lambda _:tmp_path,
            lambda _: {'baseUrl':'http://model.local/v1','model':'internal','apiKey':'LOCAL_SECRET','headers':{}},
            lambda *_: ({},'analysis'))
    body = {'username':'alice','messages':[{'role':'user','content':'你好'}]}
    with TestClient(app) as http:
        assert http.post('/chat',json=body).status_code==401
        assert http.post('/chat',headers={'x-user':'bob'},json=body).status_code==403
        result = http.post('/chat',headers={'x-user':'alice'},json=body)
        assert result.status_code==200
        assert result.headers['content-type'].startswith('application/x-ndjson')
        assert '普通回复' in result.text and 'LOCAL_SECRET' not in result.text
        assert created[0]['asynchronous'] is True and created[0]['task']=='chat'
        assert created[0]['provider']['hub_resource_id']=='chat-model'
        assert 'LOCAL_SECRET' not in str(client.kwargs['messages'])
        assert http.post('/chat',headers={'x-user':'alice'},json={**body,'temperature':5}).status_code==422
        assert http.post('/chat',headers={'x-user':'alice'},json={**body,'selected_database_sources':'all'}).status_code==422


def test_stream_error_hides_exception_details_and_empty_is_not_success():
    async def run():
        client = Client(Stream())
        chunks = [json.loads(item) async for item in chat_chunks(client,'test',[])]
        assert chunks[-1]['error']['code']=='empty_response'
        class Broken(Client):
            async def create(self,**kwargs):
                raise ValueError('password=SECRET_INTERNAL')
        broken = Broken(Stream())
        result = ''.join([item async for item in chat_chunks(broken,'test',[])])
        assert 'SECRET_INTERNAL' not in result and 'model_error' in result
        assert broken.closed
    asyncio.run(run())


def test_empty_keepalives_do_not_reset_idle_deadline():
    class Keepalive(Stream):
        async def __anext__(self):
            await asyncio.sleep(.003)
            return SimpleNamespace(choices=[])
    async def run():
        client = Client(Keepalive())
        result = [json.loads(item) async for item in chat_chunks(client,'test',[], idle_timeout=.02)]
        assert result[-1]['error']['code']=='model_timeout'
        assert client.closed and client.stream.closed
    asyncio.run(run())


@pytest.mark.parametrize('messages', [None, {}, [None], [], [{'role':'assistant','content':'x'}],
    [{'role':'user','content':{}}], [{'role':'user','content':' '}], [{'role':'user','content':'x'}]*201])
def test_invalid_messages_are_rejected(messages):
    with pytest.raises(HTTPException):
        validate_chat({'username':'alice','messages':messages},'alice')


def test_unavailable_local_metadata_is_explicit_and_chat_can_continue(tmp_path):
    (tmp_path/'database_connections.json').write_text('broken-json')
    assert '暂不可用' in build_context(tmp_path,'业务知识',[])


def test_failed_provider_preparation_returns_safe_503(monkeypatch,tmp_path):
    from plain_chat import plain_chat_response
    import hub_model_connections
    def broken(*args, **kwargs):
        raise ValueError('SECRET internal config')
    monkeypatch.setattr(hub_model_connections, 'runtime_model_provider', broken)
    async def run():
        with pytest.raises(HTTPException) as error:
            await plain_chat_response({'username':'alice','messages':[{'role':'user','content':'你好'}]},'alice',lambda _:tmp_path,broken,lambda *_:({},'analysis'))
        assert error.value.status_code == 503
        assert 'SECRET' not in error.value.detail
    asyncio.run(run())


def test_chat_invokes_saved_account_model_and_ignores_browser_reference(monkeypatch, tmp_path):
    import hub_resources
    import plain_chat
    root = tmp_path/'alice'
    root.mkdir()
    (root/'hub_resource_preferences.json').write_text(json.dumps({'model_resources':{'chat':'owned-chat'}}))
    calls = []
    class Hub:
        def resolve(self, capability, task=None):
            assert task == 'chat'
            return {'candidates':[{'resource_id':'owned-chat','eligible':True}]}
        def invoke(self, capability, operation, payload, **kwargs):
            calls.append(kwargs)
            return {'success':True, 'resource_id':'owned-chat', 'actual_model':'chat-model',
                    'result':{'content':'来自已选模型'}}
    monkeypatch.setattr(hub_resources, 'get_hub', lambda **kwargs: Hub())
    async def run():
        body={'username':'alice','messages':[{'role':'user','content':'你好'}],
              'model_provider':{'hub_resource_id':'forged','hub_task':'analysis','apiKey':'SECRET'}}
        response = await plain_chat.plain_chat_response(body,'alice',lambda user:tmp_path/user,
            lambda _: (_ for _ in ()).throw(AssertionError('legacy credentials must not be used')),
            lambda *_: ({},'analysis'))
        text=''.join([chunk async for chunk in response.body_iterator])
        assert '来自已选模型' in text and 'SECRET' not in text
    asyncio.run(run())
    assert calls == [{'task':'chat','purpose':'business','resource_id':'owned-chat'}]


def test_truncated_model_completion_is_not_marked_successful():
    class Truncated(Stream):
        async def __anext__(self):
            return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None),finish_reason='length')])
    async def run():
        client=Client(Truncated())
        result=[json.loads(item) async for item in chat_chunks(client,'test',[],idle_timeout=.02)]
        assert result[-1]['error']['code']=='incomplete_response'
        assert client.closed and client.stream.closed
    asyncio.run(run())


def test_runtime_facts_provide_version_platform_and_cautious_docker_status(monkeypatch,tmp_path):
    import plain_chat
    monkeypatch.setattr(plain_chat.platform,'system',lambda:'Linux')
    monkeypatch.setattr(plain_chat.platform,'machine',lambda:'aarch64')
    monkeypatch.setattr(plain_chat.platform,'node',lambda: (_ for _ in ()).throw(AssertionError('must not read hostname')))
    version=tmp_path/'VERSION'
    version.write_text('2.0.47\n')
    marker=tmp_path/'docker-marker'
    marker.write_text('')
    context=plain_chat.runtime_facts(version,marker)
    assert '2.0.47' in context and 'Linux' in context and 'aarch64' in context
    assert 'Docker 标记存在' in context and '不能完全保证' in context
    assert '浏览器' in context and '工作副本' in context
    assert str(tmp_path) not in context
    marker.unlink()
    assert '不能排除' in plain_chat.runtime_facts(version,marker)


def test_runtime_facts_never_return_file_contents_or_paths_on_invalid_version(tmp_path):
    import plain_chat
    version=tmp_path/'VERSION'
    version.write_text('password=SECRET\nhostname=PRIVATE_HOST')
    context=plain_chat.runtime_facts(version,tmp_path/'none')
    assert '版本：未知' in context
    assert 'SECRET' not in context and 'PRIVATE_HOST' not in context and str(tmp_path) not in context
    assert '版本：未知' in plain_chat.runtime_facts(tmp_path/'missing',tmp_path/'none')


def test_runtime_facts_are_included_in_actual_chat_context(monkeypatch,tmp_path):
    import plain_chat
    monkeypatch.setattr(plain_chat,'runtime_facts',lambda:'版本：9.8.7；服务端系统：测试系统')
    assert '版本：9.8.7' in plain_chat.build_context(tmp_path,'系统版本',[])
