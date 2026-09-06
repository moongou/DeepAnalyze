"""Fixed offline Python job protocol. Docker access exists only on the host launcher."""
from __future__ import annotations

import asyncio
import base64
import json
import re
from pathlib import Path

MAX_MESSAGE_BYTES = 16 * 1024 * 1024
MAX_SOURCE_BYTES = 512 * 1024
MAX_OUTPUT_BYTES = 1024 * 1024
JOB_TIMEOUT_SECONDS = 120


def validate_job(payload: dict) -> dict:
    if not isinstance(payload, dict) or set(payload) - {'run_id', 'source', 'input_files'}:
        raise ValueError('Unsupported job fields')
    run_id, source = payload.get('run_id'), payload.get('source')
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,96}', run_id):
        raise ValueError('Invalid run identifier')
    if not isinstance(source, str) or not source.strip() or len(source.encode()) > MAX_SOURCE_BYTES:
        raise ValueError('Invalid source')
    files = payload.get('input_files', {})
    if not isinstance(files, dict) or len(files) > 32:
        raise ValueError('Invalid input files')
    decoded = {name: _decode_file(name, value) for name, value in files.items()}
    if sum(len(value) for value in decoded.values()) > MAX_MESSAGE_BYTES // 2:
        raise ValueError('Inputs exceed job budget')
    return {'run_id': run_id, 'source': source, 'input_files': decoded}


def _decode_file(name: str, value: str) -> bytes:
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', name):
        raise ValueError('Invalid input filename')
    if name in {'.', '..', 'main.py'} or not isinstance(value, str):
        raise ValueError('Reserved input filename or invalid content')
    try:
        return base64.b64decode(value, validate=True)
    except Exception as exc:
        raise ValueError('Invalid input encoding') from exc


def build_container_command(image: str, staging: Path, name: str) -> list:
    """All arguments come from host policy; submitted jobs cannot choose these values."""
    return ['docker', 'run', '--rm', '--pull', 'never', '--name', name,
            '--network', 'none', '--read-only', '--cap-drop', 'ALL',
            '--security-opt', 'no-new-privileges', '--user', '65534:65534',
            '--cpus', '1', '--memory', '1g', '--memory-swap', '1g', '--pids-limit', '64',
            '--ulimit', 'fsize=16777216:16777216', '--log-driver', 'none',
            '--tmpfs', '/tmp:rw,noexec,nosuid,size=67108864',
            '--mount', f'type=bind,source={staging / "input"},target=/input,readonly',
            '--mount', f'type=bind,source={staging / "output"},target=/output',
            '--workdir', '/output', '--env', 'MPLCONFIGDIR=/tmp/matplotlib',
            '--env', 'DEEPANALYZE_OFFLINE=1', '--env', 'PYTHONDONTWRITEBYTECODE=1',
            '--entrypoint', 'python', image, '-I', '/input/main.py']


class IsolatedExecutor:
    """Client has no Docker permissions; unavailable launcher fails closed."""
    def __init__(self, socket_path: Path, jobs_root: Path = None):
        self.socket_path = str(socket_path)

    async def execute(self, run_id: str, source: str, input_files: dict = None) -> dict:
        payload = {'run_id': run_id, 'source': source,
                   'input_files': {name: base64.b64encode(value).decode()
                                   for name, value in (input_files or {}).items()}}
        validate_job(payload)
        encoded = json.dumps(payload).encode() + b'\n'
        if len(encoded) > MAX_MESSAGE_BYTES:
            raise ValueError('Job exceeds transport budget')
        try:
            return await asyncio.wait_for(self._request(encoded), JOB_TIMEOUT_SECONDS + 15)
        except (OSError, asyncio.TimeoutError, ValueError):
            return {'status': 'unavailable', 'exit_code': None, 'stdout': '',
                    'stderr': '隔离执行器不可用，请检查内网作业服务；未在主服务执行代码。'}

    async def _request(self, encoded: bytes) -> dict:
        reader, writer = await asyncio.open_unix_connection(self.socket_path, limit=MAX_MESSAGE_BYTES)
        try:
            writer.write(encoded)
            await writer.drain()
            result = json.loads(await reader.readline())
            if not isinstance(result, dict) or result.get('status') not in {'completed', 'failed', 'timeout', 'output_limit'}:
                raise ValueError('Invalid launcher response')
            return result
        finally:
            writer.close()
            await writer.wait_closed()
