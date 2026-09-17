"""Authenticated, bounded imports from a browser-selected directory into a session copy."""
import asyncio
from inspect import isawaitable
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import uuid

from fastapi import APIRouter, HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.responses import JSONResponse

from business_knowledge.api_limits import BodyTooLarge, _declared_body_error, make_rate_limiter
from tactics.documents import extract_segments
from tactics.formats import EXTENSIONS

LOG = logging.getLogger(__name__)
MAX_FILES = 20
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
READ_CHUNK_BYTES = 256 * 1024
FORM_OVERHEAD_BYTES = 1024 * 1024
DATA_EXTENSIONS = frozenset({'.json', '.jsonl', '.ndjson', '.parquet', '.arrow', '.feather', '.xml', '.log'})
ALLOWED_EXTENSIONS = EXTENSIONS | DATA_EXTENSIONS
SIDECAR_EXTENSIONS = EXTENSIONS - {'.txt', '.md', '.csv', '.tsv'}
RESERVED_NAMES = frozenset({'_document_text', 'credentials.json', 'secrets.json', 'credentials', 'secrets'})


class UserWorkspaceBodyLimitMiddleware:
    """Bound actual bytes before the multipart parser can spool a large request."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        protected = scope.get('path', '').rstrip('/') in ('/api/user-workspace/import', '/v1/user-workspace/import')
        if scope['type'] != 'http' or not protected:
            return await self.app(scope, receive, send)
        maximum = MAX_TOTAL_BYTES + FORM_OVERHEAD_BYTES
        error = _declared_body_error(scope, maximum)
        if error is not None:
            return await error(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message['type'] == 'http.request':
                received += len(message.get('body', b''))
                if received > maximum:
                    raise BodyTooLarge('工作空间导入超过100MB，请分批导入。')
            return message
        async def limited_send(message):
            # Starlette converts multipart exceptions to 400; retain quota semantics.
            if received > maximum and message['type'] == 'http.response.start':
                message = {**message, 'status': 413}
            await send(message)

        try:
            await self.app(scope, limited_receive, limited_send)
        except BodyTooLarge:
            await JSONResponse({'detail': '工作空间导入超过100MB，请分批导入。'}, status_code=413)(scope, receive, send)


def _relative_path(value):
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise ValueError('文件相对路径不合法。')
    if '\\' in value or ':' in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('文件路径不能包含盘符、反斜线或控制字符。')
    parts = value.split('/')
    if len(parts) > 20 or any(not part or part.startswith('.') or len(part) > 240 for part in parts):
        raise ValueError('文件路径不能包含空层级、隐藏文件或上级目录。')
    if any(part.casefold() in RESERVED_NAMES for part in parts):
        raise ValueError('不能导入密钥配置或系统保留目录。')
    path = PurePosixPath(value)
    if path.is_absolute() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError('请选择数据表格、文档或文本文件；不支持可执行脚本和密钥文件。')
    return path


def _validate_form(form):
    if set(form.keys()) != {'files', 'paths', 'session_id'}:
        raise ValueError('只接受文件、相对路径和会话标识。')
    if len(form.getlist('paths')) != 1 or len(form.getlist('session_id')) != 1:
        raise ValueError('会话与文件路径参数不能重复。')
    session = form['session_id']
    if not isinstance(session, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', session):
        raise ValueError('会话标识不合法，请重新开启会话。')
    raw_paths = form['paths']
    if not isinstance(raw_paths, str) or len(raw_paths) > 32000:
        raise ValueError('文件路径列表过大或不合法。')
    try:
        paths = json.loads(raw_paths)
    except json.JSONDecodeError as exc:
        raise ValueError('文件路径列表必须是有效的JSON数组。') from exc
    files = tuple(form.getlist('files'))
    if not isinstance(paths, list) or not 1 <= len(files) <= MAX_FILES or len(paths) != len(files):
        raise ValueError('每次导入1至20个文件，文件与相对路径须一一对应。')
    if not all(isinstance(file, UploadFile) for file in files):
        raise ValueError('上传内容不是文件。')
    normalized = tuple(_relative_path(path) for path in paths)
    keys = tuple(str(path).casefold() for path in normalized)
    if len(set(keys)) != len(keys) or any(a.startswith(b + '/') for a in keys for b in keys if a != b):
        raise ValueError('本批文件路径重复或存在目录冲突。')
    return session, tuple(zip(normalized, files))


def _input_root(workspace):
    workspace = Path(workspace).absolute()
    if any(path.is_symlink() for path in (workspace, *workspace.parents)):
        raise ValueError('工作空间目录不能是符号链接。')
    workspace.mkdir(parents=True, exist_ok=True)
    root = workspace
    for component in ('inputs', 'user_workspace'):
        root = root / component
        if root.is_symlink():
            raise ValueError('工作空间输入目录不能是符号链接。')
        root.mkdir(exist_ok=True)
    return workspace, root


async def _copy_file(upload, target, available):
    size = 0
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as stream:
        while True:
            chunk = await upload.read(READ_CHUNK_BYTES)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_FILE_BYTES or size > available:
                raise HTTPException(413, '单个文件不能超过25MB，每批文件不能超过100MB。')
            stream.write(chunk)
    if not size:
        raise ValueError('不能导入空文件。')
    return size


def _extract_document(source, stage, number):
    if source.suffix.lower() not in SIDECAR_EXTENSIONS:
        return {}, ()
    try:
        segments = extract_segments(source.name, source.read_bytes())
    except ValueError:
        return {'extraction_status': 'unavailable'}, (f'{source.name}：原件已导入，但未能提取正文；请检查格式、加密、扫描页面或本地转换组件。',)
    relative = Path('_document_text') / f'{number:02d}.txt'
    target = stage / relative
    target.parent.mkdir(exist_ok=True)
    text = '以下仅为提取文字，不代表已理解图片、图表或完整原版式。\n\n'
    target.write_text(text + '\n\n'.join(f"[{segment['anchor']}]\n{segment['text']}" for segment in segments), encoding='utf-8')
    return {'text_path': relative.as_posix(), 'extraction_status': 'text_extracted'}, (f'{source.name}：已提取正文，图片、图表与原始版式仍须结合原件核对。',)


async def _extract_safely(target, stage, number):
    # A cancelled HTTP request must not delete staging while a converter writes it.
    worker = asyncio.create_task(asyncio.to_thread(_extract_document, target, stage, number))
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        await worker
        raise


async def _import_batch(workspace, pairs):
    workspace, root = _input_root(workspace)
    batch = uuid.uuid4().hex
    stage = Path(tempfile.mkdtemp(prefix='.import-', dir=root))
    result, warnings, total = (), (), 0
    try:
        for number, (relative, upload) in enumerate(pairs, 1):
            target = stage / relative
            size = await _copy_file(upload, target, MAX_TOTAL_BYTES - total)
            extra, notes = await _extract_safely(target, stage, number)
            result = (*result, {'name': relative.name, 'path': relative.as_posix(), 'size': size,
                               'extraction_status': 'original', **extra})
            warnings, total = (*warnings, *notes), total + size
        destination = root / batch
        if destination.exists() or destination.is_symlink():
            raise ValueError('导入批次冲突，请重试。')
        os.rename(stage, destination)
        prefix = destination.relative_to(workspace)
        files = [{**row, 'path': (prefix / row['path']).as_posix(),
                  **({'text_path': (prefix / row['text_path']).as_posix()} if row.get('text_path') else {})} for row in result]
        return {'files': files, 'warnings': list(warnings)}
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def create_user_workspace_router(resolve_user, get_workspace):
    """get_workspace(owner, session_id) must resolve only this owner's private session."""
    router = APIRouter(prefix='/api/user-workspace', tags=['user-workspace'])
    rate = make_rate_limiter()

    @router.post('/import')
    async def import_files(request: Request):
        owner = resolve_user(request)
        owner = await owner if isawaitable(owner) else owner
        if not owner:
            raise HTTPException(401, '请先登录。')
        rate(str(owner), 10)
        try:
            async with request.form(max_files=MAX_FILES, max_fields=2, max_part_size=65536) as form:
                session, pairs = _validate_form(form)
                return await _import_batch(get_workspace(str(owner), session), pairs)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            LOG.warning('User workspace import failed: %s', type(exc).__name__)
            raise HTTPException(503, '工作空间文件写入失败，请检查存储权限和可用磁盘空间。') from exc

    return router
