"""Atomic reads and writes of the JSON state files kept under the data directory."""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

PRIVATE_FILE_MODE = 0o600


class StateFileError(RuntimeError):
    """A state file could not be read or written; existing content is kept."""


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default


def write_json_atomic(path: Path, payload: Any, *, mode: int = PRIVATE_FILE_MODE) -> None:
    """Write through a same-directory temporary file so readers never see a partial file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_name, mode)
        os.replace(temporary_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary_name)
        raise
    # 同步目录项：重命名本身也要落盘，掉电后不会退回旧文件。
    with contextlib.suppress(OSError):
        directory = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def read_state(path: Path, *, label: str) -> Any:
    """Read a state file, turning damage into an explicit, non-destructive failure."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeError) as error:
        raise StateFileError(f"{label}无法读取，请修复文件或从备份恢复；未覆盖原文件。") from error
