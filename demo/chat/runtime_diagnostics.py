"""Authenticated local diagnostics: no Docker socket, commands, or network probes."""
from __future__ import annotations

import inspect
import os
import platform
import shutil
from importlib.metadata import PackageNotFoundError, version as package_version
from pathlib import Path
from tempfile import TemporaryFile

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from business_knowledge.api_limits import make_rate_limiter

DEPENDENCIES = ('pyarrow', 'pandas', 'openai', 'sqlalchemy', 'pyodps', 'weasyprint', 'python-docx')
MIN_FREE_BYTES = 2 * 1024 ** 3


def _check(name, status, message):
    return {'name': name, 'status': status, 'message': message}


def _dependency(name):
    try:
        return _check(name, 'ok', package_version(name))
    except PackageNotFoundError:
        return _check(name, 'warning', '组件未安装，请使用包含此组件的离线镜像；不要运行时联网安装。')


def _storage(root: Path):
    if not root.is_dir():
        return [_check('工作区写入', 'warning', '工作区尚未建立；请先创建会话，或检查持久化卷挂载。')]
    try:
        free = shutil.disk_usage(root).free
        disk = _check('磁盘空间', 'ok' if free >= MIN_FREE_BYTES else 'warning',
                      f'可用 {free / 1024 ** 3:.2f} GiB；低于 2 GiB 时请先清理已备份产物或扩容。')
        with TemporaryFile(dir=root) as probe:
            probe.write(b'deepanalyze-diagnostics')
            probe.flush()
        return [disk, _check('工作区写入', 'ok', '临时写入检查通过，未修改业务文件。')]
    except OSError:
        return [_check('工作区写入', 'error', '存储不可写或空间不足，请检查卷权限、只读挂载及磁盘容量。')]


def collect_diagnostics(root: Path, *, version='unknown'):
    container = Path('/.dockerenv').exists() or Path('/run/.containerenv').exists()
    checks = [_dependency(name) for name in DEPENDENCIES] + _storage(root)
    return {
        'version': version, 'architecture': platform.machine(), 'os': platform.system(),
        'python': platform.python_version(), 'container': container,
        'offline': os.getenv('DEEPANALYZE_OFFLINE', '').lower() in ('1', 'true', 'yes'),
        'checks': checks,
        'notes': [
            '此检查不代表模型或数据库已连通；请在对应设置中执行实际连接测试。',
            '容器内 localhost 指本容器；宿主服务请使用可达内网地址或 host.docker.internal。',
            '长分析需在入口代理关闭缓冲并保留 Authorization；文件预览与下载使用页面同源入口。',
            '本页仅诊断，不控制 Docker，不读取密钥，也不会联网下载依赖。',
        ],
    }


def create_runtime_diagnostics_router(root_for_user, resolve_user, *, version='unknown'):
    """root_for_user(username) -> existing account workspace; resolve_user(Request)."""
    limiter = make_rate_limiter()
    router = APIRouter(tags=['runtime-diagnostics'])

    async def account(request: Request):
        user = resolve_user(request)
        user = await user if inspect.isawaitable(user) else user
        if not isinstance(user, str) or not user:
            raise HTTPException(401, '请先登录。')
        limiter('runtime-diagnostics:' + user, 10)
        return user

    @router.get('/api/runtime-diagnostics')
    @router.get('/v1/runtime-diagnostics')
    async def diagnostics(user: str = Depends(account)):
        root = root_for_user(user)
        root = await root if inspect.isawaitable(root) else root
        try:
            data = await run_in_threadpool(collect_diagnostics, Path(root), version=version)
            return {'success': True, 'data': data}
        except Exception:
            raise HTTPException(503, '诊断暂时不可用，请检查服务日志及存储权限。') from None

    return router
