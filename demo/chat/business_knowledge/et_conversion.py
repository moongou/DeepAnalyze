"""Bounded local conversion for WPS ET files that cannot be parsed directly."""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Lock
from typing import Iterator, Optional

from .models import KnowledgeImportError
from .safety import require_file


ET_CONVERTER_TIMEOUT_SECONDS = 45
_CONVERTER_NAMES = ("soffice", "libreoffice")
_SNAPSHOT_NAME = "source.et"
_OUTPUT_NAME = "source.xlsx"
_MACOS_OPEN = "/usr/bin/open"
_MACOS_CONVERTER_LOCK = Lock()


def _find_executable() -> Optional[str]:
    for name in _CONVERTER_NAMES:
        executable = shutil.which(name)
        if executable:
            return executable
    return None


def _converted_output(output_dir: Path) -> Path:
    expected = output_dir / _OUTPUT_NAME
    candidates = tuple(
        item for item in output_dir.glob("*.xlsx")
        if item.is_file() and not item.is_symlink()
    )
    if expected in candidates:
        require_file(expected)
        return expected
    if len(candidates) == 1:
        require_file(candidates[0])
        return candidates[0]
    raise KnowledgeImportError("ET 自动转换未生成可读取的 XLSX 文件。", "needs_conversion")


def _soffice_arguments(snapshot: Path, output_dir: Path, profile_dir: Path) -> list:
    return [
        "--headless",
        "--nologo",
        "--nodefault",
        "--nolockcheck",
        "--norestore",
        "--convert-to", "xlsx",
        "--outdir", str(output_dir),
        "-env:UserInstallation={}".format(profile_dir.as_uri()),
        str(snapshot),
    ]


def _converter_command(executable: str, arguments: list, profile_dir: Path) -> list:
    if sys.platform != "darwin":
        return [executable, *arguments]
    return [
        _MACOS_OPEN,
        "-n",
        "-W",
        "-g",
        "--stdin", os.devnull,
        "--stdout", os.devnull,
        "--stderr", os.devnull,
        "--env", "HOME={}".format(profile_dir),
        "--env", "SAL_DISABLE_OPENCL=1",
        "-a", "LibreOffice",
        "--args",
        *arguments,
    ]


def _converter_environment() -> dict:
    environment = {**os.environ}
    if sys.platform == "darwin":
        # macOS app bundles ship only the osx VCL plugin. Forcing svp falls
        # back to Cocoa startup anyway and can abort during AppKit registration.
        environment.pop("SAL_USE_VCLPLUGIN", None)
        return environment
    environment["SAL_USE_VCLPLUGIN"] = "svp"
    return environment


@contextmanager
def _macos_converter_slot() -> Iterator[None]:
    if sys.platform != "darwin":
        yield
        return
    if not _MACOS_CONVERTER_LOCK.acquire(timeout=ET_CONVERTER_TIMEOUT_SECONDS):
        raise KnowledgeImportError("ET 自动转换正在处理中，请稍后重试。", "needs_conversion")
    try:
        yield
    finally:
        _MACOS_CONVERTER_LOCK.release()


@contextmanager
def converted_et(path: Path) -> Iterator[Path]:
    """Yield a safely converted temporary XLSX without modifying the uploaded ET."""
    executable = _find_executable()
    if not executable:
        raise KnowledgeImportError("此 ET 需要本机 LibreOffice 自动转换，但当前运行环境没有可用的 soffice。", "needs_conversion")
    with tempfile.TemporaryDirectory(prefix="deepanalyze-et-") as temporary:
        root = Path(temporary)
        snapshot = root / _SNAPSHOT_NAME
        output_dir = root / "output"
        profile_dir = root / "profile"
        output_dir.mkdir()
        profile_dir.mkdir()
        shutil.copyfile(path, snapshot)
        command = _converter_command(executable, _soffice_arguments(snapshot, output_dir, profile_dir), profile_dir)
        try:
            with _macos_converter_slot():
                completed = subprocess.run(
                    command,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    shell=False, timeout=ET_CONVERTER_TIMEOUT_SECONDS, check=False,
                    env=_converter_environment(),
                )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise KnowledgeImportError("此 ET 的本机自动转换失败或超时；请保留该文件并联系管理员提供样本以扩展兼容性。", "needs_conversion") from error
        if completed.returncode != 0:
            raise KnowledgeImportError("此 ET 的本机自动转换失败；请保留该文件并联系管理员提供样本以扩展兼容性。", "needs_conversion")
        yield _converted_output(output_dir)
