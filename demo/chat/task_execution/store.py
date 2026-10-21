"""Account-isolated, atomic task snapshots with compare-and-swap run guards."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

from .contracts import LedgerError, identifier, require_run
from .ledger import create_ledger, resume_ledger

_STORE_LOCK = RLock()
MAX_LEDGER_BYTES = 16 * 1024 * 1024


class TaskExecutionStore:
    def __init__(self, configs_root):
        self.root = Path(configs_root).resolve()

    def _path(self, owner, session):
        owner, session = identifier(owner, '账户'), identifier(session, '会话')
        if ':' in owner or ':' in session:
            raise LedgerError('账户或会话编号无效')
        directory = self.root / owner / 'task_execution'
        path = directory / f'{session}.json'
        if any(item.is_symlink() for item in (self.root / owner, directory, path)):
            raise LedgerError('账本路径不能是符号链接')
        if not path.resolve().is_relative_to(self.root):
            raise LedgerError('账本路径无效')
        return path

    @contextmanager
    def _locked(self, path):
        with _STORE_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            lock_path = path.with_suffix('.lock')
            if lock_path.is_symlink():
                raise LedgerError('账本锁路径无效')
            with lock_path.open('a') as handle:
                try:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                except ImportError:
                    pass  # Windows still has the in-process lock; one backend owns a session.
                try:
                    yield
                finally:
                    if os.name != 'nt':
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _read(self, path):
        if not path.exists():
            return None
        if path.stat().st_size > MAX_LEDGER_BYTES:
            raise LedgerError('账本超过读取限额')
        try:
            value = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise LedgerError('账本读取失败') from exc
        if not isinstance(value, dict) or value.get('schema_version') != 1:
            raise LedgerError('账本版本不兼容')
        return value

    def _write(self, path, ledger):
        payload = json.dumps(ledger, ensure_ascii=False, allow_nan=False, indent=2)
        if len(payload.encode('utf-8')) > MAX_LEDGER_BYTES:
            raise LedgerError('账本超过保存限额')
        temporary = None
        try:
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent,
                                             suffix='.tmp', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    def load(self, owner, session):
        path = self._path(owner, session)
        if not path.exists():
            return None
        with self._locked(path):
            return self._read(path)

    def create(self, owner, session, plan, run_id):
        path = self._path(owner, session)
        ledger = {**create_ledger(plan, run_id), 'owner': owner, 'session_id': session}
        with self._locked(path):
            if path.exists():
                raise LedgerError('会话已有任务账本，请恢复已有计划')
            self._write(path, ledger)
        return ledger

    def update(self, owner, session, run_id, transform):
        path = self._path(owner, session)
        with self._locked(path):
            previous = self._read(path)
            if previous is None:
                raise LedgerError('任务账本不存在')
            require_run(previous, run_id)
            updated = transform(previous)
            if updated.get('active_run_id') != run_id or updated.get('owner') != owner or updated.get('session_id') != session:
                raise LedgerError('账本所属账户、会话或运行发生变化')
            self._write(path, updated)
            return updated

    def resume(self, owner, session, new_run_id):
        path = self._path(owner, session)
        with self._locked(path):
            previous = self._read(path)
            if previous is None:
                raise LedgerError('任务账本不存在')
            updated = resume_ledger(previous, new_run_id)
            self._write(path, updated)
            return updated
