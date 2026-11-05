"""Business resource boundary using the standard portable Hub SDK only."""
from __future__ import annotations
import asyncio
import importlib.util
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HUB_DIR = Path(os.environ.get('HUB_CONFIG_PATH', str(PROJECT_ROOT / '.hub' / 'agent.json'))).parent


def _module(name):
    path = HUB_DIR / (name + '.py')
    spec = importlib.util.spec_from_file_location('_project_' + name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError('Hub SDK missing; install the project connection kit')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def get_hub(timeout=120):
    hub = _module('hub_client').HubClient(HUB_DIR / 'agent.json', timeout=timeout)
    override = os.environ.get('HUB_BASE_URL')
    if override:
        hub.config = {**hub.config, 'hub': {**hub.config['hub'], 'base_url': override}}
        hub._validate(hub.config)
    return hub


def invoke(capability, operation, payload, task=None, purpose='business', timeout=120, resource_id=None):
    return get_hub(timeout=timeout).invoke(capability, operation, payload, task=task, purpose=purpose,
                                         **({'resource_id': resource_id} if resource_id else {}))


def openai_client(task='analysis', asynchronous=False, purpose='business', timeout=120,
                  provider=None, resource_id=None):
    module = _module('hub_openai')
    factory = module.AsyncHubOpenAI if asynchronous else module.HubOpenAI
    config = provider if isinstance(provider, dict) else {}
    selected_task = config.get('hub_task') or task
    selected_resource = resource_id if resource_id is not None else config.get('hub_resource_id')
    return factory(lambda: get_hub(timeout=timeout), task=selected_task, purpose=purpose,
                   resource_id=selected_resource or None,
                   timeout_factory=lambda value: get_hub(timeout=value), timeout=timeout)


def install_resource_routes(app, resource_prefixes=(), resolve_user=None):
    from fastapi.responses import JSONResponse
    from business_knowledge.api_limits import make_rate_limiter
    from fastapi import HTTPException
    rate = make_rate_limiter()

    @app.middleware('http')
    async def hub_resources(request, call_next):
        path = request.url.path
        if path.startswith('/v1/'):
            path = '/api/' + path[4:]
        if path == '/api/resources' and request.method == 'GET':
            if resolve_user is not None:
                owner = resolve_user(request)
                if not owner:
                    return JSONResponse({'detail': '请先登录后查看资源状态。'}, status_code=401)
                try:
                    rate(owner, 90)
                except HTTPException as error:
                    return JSONResponse({'detail': error.detail}, status_code=error.status_code, headers=error.headers)
            try:
                return JSONResponse(await asyncio.to_thread(get_hub().resource_status))
            except Exception:
                return JSONResponse({'registered': False, 'requirements': [],
                    'management_url': 'http://127.0.0.1:5680/#projects',
                    'error': 'Hub unavailable or project not registered; no direct fallback'}, status_code=503)
        if any(path.startswith(prefix) for prefix in resource_prefixes) and path != '/api/llm/chat':
            return JSONResponse({'detail': 'Resources are managed only in Agent Resource Hub',
                'management_url': 'http://127.0.0.1:5680/#projects'}, status_code=409)
        return await call_next(request)
