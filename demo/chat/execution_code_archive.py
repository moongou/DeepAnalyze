"""Private, exact-byte evidence archives for original model execution blocks."""

import hashlib
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Dict
from uuid import uuid4


MAX_CODE_BYTES = 512 * 1024
MAX_INDEX = 1_000_000
_COMPONENT = re.compile(r"[\w@.+-]{1,128}", re.UNICODE)


class CodeArchiveError(ValueError):
    """The original code could not be safely archived; never include its text."""


def _component(value: str) -> str:
    if (
        not isinstance(value, str)
        or _COMPONENT.fullmatch(value) is None
        or value in {".", ".."}
    ):
        raise CodeArchiveError("代码归档的账户、会话或运行编号无效")
    return value


def _index(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_INDEX:
        raise CodeArchiveError("代码归档的轮次或代码块编号无效")
    return value


def _source_bytes(code: str) -> bytes:
    if not isinstance(code, str):
        raise CodeArchiveError("代码归档内容必须是字符串")
    try:
        payload = code.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise CodeArchiveError("代码归档内容编码无效") from exc
    if len(payload) > MAX_CODE_BYTES:
        raise CodeArchiveError("原始执行代码超过512KiB归档限额")
    return payload


def _open_directory(parent_fd: int, name: str) -> int:
    try:
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
    except FileExistsError:
        # Existing directories are opened without following symbolic links.
        return os.open(
            name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd
        )
    return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)


@contextmanager
def _archive_directory(root: Path, components: tuple):
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise CodeArchiveError("当前文件系统不支持安全代码归档")
    import fcntl

    absolute = root.absolute()
    names = (*absolute.parts[1:], *components)
    if any(name in {".", ".."} for name in names):
        raise CodeArchiveError("代码归档根目录无效")
    with ExitStack() as handles:
        directory_fd = os.open(
            absolute.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        )
        handles.callback(os.close, directory_fd)
        for name in names:
            directory_fd = _open_directory(directory_fd, name)
            handles.callback(os.close, directory_fd)
        # Each call opens its own descriptor. flock serializes threads/processes
        # before either existence checks or publication, retaining file identity.
        fcntl.flock(directory_fd, fcntl.LOCK_EX)
        try:
            yield directory_fd
        finally:
            fcntl.flock(directory_fd, fcntl.LOCK_UN)


def _existing_archive(directory_fd: int, name: str, payload: bytes) -> bool:
    try:
        descriptor = os.open(
            name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd
        )
    except FileNotFoundError:
        return False
    with os.fdopen(descriptor, "rb") as handle:
        metadata = os.fstat(handle.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            raise CodeArchiveError("既有代码归档文件类型或权限异常")
        if metadata.st_nlink != 1 or metadata.st_size != len(payload):
            raise CodeArchiveError("既有代码归档校验失败")
        if handle.read(MAX_CODE_BYTES + 1) != payload:
            raise CodeArchiveError("既有代码归档校验失败")
    return True


def _atomic_write(directory_fd: int, name: str, payload: bytes) -> None:
    temporary = f".{uuid4().hex}.tmp"
    descriptor = os.open(
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        mode=0o600,
        dir_fd=directory_fd,
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if _existing_archive(directory_fd, name, payload):
            return
        os.replace(temporary, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory_fd)
        except FileNotFoundError:
            pass  # Atomic replacement already consumed the temporary file.


def save_execution_code(
    configs_root,
    owner: str,
    session: str,
    run_id: str,
    code: str,
    round_index: int,
    block_index: int,
) -> Dict[str, str]:
    """Archive exact UTF-8 source without executing it or adding injected helpers.

    Returned paths are relative to the authenticated owner's private config
    directory. POSIX directory descriptors prevent symlink path redirection.
    """
    owner, session, run_id = (_component(item) for item in (owner, session, run_id))
    round_index, block_index = (_index(item) for item in (round_index, block_index))
    payload = _source_bytes(code)
    digest = hashlib.sha256(payload).hexdigest()
    filename = f"r{round_index}-b{block_index}-{digest}.py"
    relative = Path("task_execution_code") / session / run_id / filename
    try:
        with _archive_directory(
            Path(configs_root), (owner, *relative.parts[:-1])
        ) as directory_fd:
            if not _existing_archive(directory_fd, filename, payload):
                _atomic_write(directory_fd, filename, payload)
    except OSError as exc:
        raise CodeArchiveError("原始执行代码安全归档失败") from exc
    return {"raw_code_hash": digest, "raw_code_path": relative.as_posix()}
