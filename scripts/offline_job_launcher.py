#!/usr/bin/env python3
"""Host-only, serial Unix socket service for fixed Python jobs.

Run as an administrator-managed service with access to Docker. The socket must
be mounted into the application; Docker's socket must never be mounted there.
Only source and bounded input bytes are accepted, never host paths or commands.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import selectors
import socketserver
import subprocess
import sys
import tempfile
import time
import uuid

_script_root = Path(__file__).resolve().parent
_package_root = _script_root if (_script_root / 'demo/chat').exists() else _script_root.parent
sys.path.insert(0, str(_package_root / 'demo/chat'))
from analysis_assurance.executor import (JOB_TIMEOUT_SECONDS, MAX_MESSAGE_BYTES,
    MAX_OUTPUT_BYTES, build_container_command, validate_job)


def _collect(process, timeout: float) -> tuple:
    deadline, output, status = time.monotonic() + timeout, b'', 'completed'
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while selector.get_map():
            if time.monotonic() >= deadline:
                status = 'timeout'
                break
            for key, _ in selector.select(timeout=.1):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                output = output + chunk
                if len(output) > MAX_OUTPUT_BYTES:
                    return 'output_limit', output[:MAX_OUTPUT_BYTES]
    return status, output


def _artifacts(directory: Path) -> dict:
    files = tuple(path for path in directory.iterdir() if path.is_file() and not path.is_symlink())
    if len(files) > 32 or sum(path.stat().st_size for path in files) > MAX_MESSAGE_BYTES // 2:
        return {}
    return {path.name: base64.b64encode(path.read_bytes()).decode() for path in files}


def run_job(payload: dict, image: str, staging_root: Path) -> dict:
    job = validate_job(payload)
    with tempfile.TemporaryDirectory(prefix='job-', dir=staging_root) as temporary:
        staging = Path(temporary)
        (staging / 'input').mkdir(mode=0o755)
        (staging / 'output').mkdir(mode=0o777)
        (staging / 'output').chmod(0o777)
        (staging / 'input' / 'main.py').write_text(job['source'], encoding='utf-8')
        for name, data in job['input_files'].items():
            (staging / 'input' / name).write_bytes(data)
        for path in (staging / 'input').iterdir():
            path.chmod(0o444)
        container_name = 'da-job-' + uuid.uuid4().hex
        command = build_container_command(image, staging, container_name)
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            status, output = _collect(process, JOB_TIMEOUT_SECONDS)
            if status != 'completed':
                process.kill()
            code = process.wait(timeout=5)
        finally:
            # Killing the Docker CLI alone does not stop the job container.
            subprocess.run(['docker', 'rm', '-f', container_name], capture_output=True, timeout=15, check=False)
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
        return {'status': status if status != 'completed' or code == 0 else 'failed',
                'exit_code': code, 'stdout': output.decode('utf-8', errors='replace'),
                'stderr': '', 'artifacts': _artifacts(staging / 'output')}


class JobHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        try:
            raw = self.rfile.readline(MAX_MESSAGE_BYTES + 1)
            if len(raw) > MAX_MESSAGE_BYTES or not raw.endswith(b'\n'):
                raise ValueError('Request too large')
            result = run_job(json.loads(raw), self.server.image, self.server.staging_root)
        except Exception:
            result = {'status': 'failed', 'exit_code': None, 'stdout': '',
                      'stderr': '作业被拒绝或隔离执行失败，请联系管理员查看作业服务。'}
        self.wfile.write(json.dumps(result).encode() + b'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--socket', required=True, type=Path)
    parser.add_argument('--staging-root', required=True, type=Path)
    parser.add_argument('--image', required=True, help='Preloaded image ID (sha256:...)')
    args = parser.parse_args()
    # Pin the host-approved image identity once; jobs cannot choose another tag.
    image = subprocess.check_output(['docker', 'image', 'inspect', args.image,
                                     '--format', '{{.Id}}'], text=True).strip()
    if not image.startswith('sha256:'):
        raise ValueError('Unable to resolve preloaded executor image')
    args.staging_root.mkdir(parents=True, mode=0o700, exist_ok=True)
    if args.staging_root.is_symlink() or args.staging_root.stat().st_mode & 0o022:
        raise ValueError('Staging root must be private and not writable by other users')
    args.socket.parent.mkdir(parents=True, exist_ok=True)
    # Never unlink arbitrary pre-existing paths; stale sockets require operator inspection.
    if args.socket.exists() or args.socket.is_symlink():
        raise ValueError('Socket path already exists')
    with socketserver.UnixStreamServer(str(args.socket), JobHandler) as server:
        os.chmod(args.socket, 0o660)
        server.image, server.staging_root = image, args.staging_root
        try:
            server.serve_forever()
        finally:
            args.socket.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
