"""Bounded, local Python formatting for display copies, never for execution.

Call the synchronous entry point from a thread pool in asynchronous routes.
The subprocess parses source as data; it never imports or executes that source.
"""

import ast
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, Optional


BLACK_VERSION = "25.1.0"  # Pinned stable style with Python 3.9 runtime support.
MAX_CODE_BYTES = 64 * 1024
MAX_FORMATTED_BYTES = 4 * MAX_CODE_BYTES
MAX_WORKER_RESPONSE_BYTES = 8 * MAX_FORMATTED_BYTES
FORMAT_TIMEOUT_SECONDS = 5
LINE_LENGTH = 100
_FALLBACK_STATUSES = frozenset({"invalid_syntax", "unavailable", "unsafe", "error"})


def _fingerprint(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8", errors="surrogatepass")).hexdigest()


def _result(
    code: str,
    status: str,
    formatted: Optional[str] = None,
    version: Optional[str] = None,
) -> Dict[str, Any]:
    display = code if formatted is None else formatted
    return {
        "original_code": code,
        "formatted_code": display,
        "changed": display != code,
        "status": status,
        "formatter_version": version,
        "original_hash": _fingerprint(code),
        "formatted_hash": _fingerprint(display),
    }


def _ast_signature(code: str) -> str:
    return ast.dump(ast.parse(code, type_comments=True), include_attributes=False)


def _format_in_worker(code: str) -> Dict[str, Any]:
    """Run all parser/formatter work inside the parent's time budget."""
    try:
        original_ast = _ast_signature(code)
    except (SyntaxError, ValueError, RecursionError):
        return {"status": "invalid_syntax"}
    try:
        import black
    except ImportError:
        return {"status": "unavailable"}
    if black.__version__ != BLACK_VERSION:
        return {"status": "unavailable"}
    try:
        mode = black.Mode(line_length=LINE_LENGTH, string_normalization=False)
        formatted = black.format_file_contents(code, fast=False, mode=mode)
        return _verify_formatted(code, original_ast, formatted, black, mode)
    except black.NothingChanged:
        return {
            "status": "unchanged",
            "formatted_code": code,
            "formatter_version": BLACK_VERSION,
        }
    except black.InvalidInput:
        return {"status": "invalid_syntax"}
    except Exception:
        # Formatter errors may include the original code. Do not log their text.
        return {"status": "error"}


def _verify_formatted(
    code: str, original_ast: str, formatted: str, black: Any, mode: Any
) -> Dict[str, Any]:
    if len(formatted.encode("utf-8")) > MAX_FORMATTED_BYTES:
        return {"status": "unsafe"}
    if _ast_signature(formatted) != original_ast:
        return {"status": "unsafe"}
    try:
        repeated = black.format_file_contents(formatted, fast=False, mode=mode)
    except black.NothingChanged:
        repeated = formatted
    if repeated != formatted:
        return {"status": "unsafe"}
    return {
        "status": "formatted" if formatted != code else "unchanged",
        "formatted_code": formatted,
        "formatter_version": BLACK_VERSION,
    }


def _decode_worker_result(code: str, output: bytes) -> Dict[str, Any]:
    if len(output) > MAX_WORKER_RESPONSE_BYTES:
        return _result(code, "unsafe")
    payload = json.loads(output)
    if not isinstance(payload, dict):
        return _result(code, "error")
    status = payload.get("status")
    if status in _FALLBACK_STATUSES:
        return _result(code, status)
    formatted = payload.get("formatted_code")
    if status not in {"formatted", "unchanged"} or not isinstance(formatted, str):
        return _result(code, "error")
    if payload.get("formatter_version") != BLACK_VERSION:
        return _result(code, "unsafe")
    if len(formatted.encode("utf-8")) > MAX_FORMATTED_BYTES:
        return _result(code, "unsafe")
    return _result(code, status, formatted, BLACK_VERSION)


def format_python_for_display(code: str) -> Dict[str, Any]:
    """Return a formatted display copy and hashes, or the exact input on failure.

    No source files, session history, model calls, or execution state are changed.
    Callers must continue to use ``original_code`` for execution/error line numbers.
    """
    if not isinstance(code, str):
        raise TypeError("code must be a string")
    if not code.strip():
        return _result(code, "empty")
    try:
        encoded = code.encode("utf-8")
    except UnicodeEncodeError:
        return _result(code, "invalid_syntax")
    if len(encoded) > MAX_CODE_BYTES:
        return _result(code, "too_large")
    try:
        with TemporaryDirectory(prefix="deepanalyze-python-format-") as worker_dir:
            completed = subprocess.run(
                [sys.executable, "-I", str(Path(__file__).resolve()), "--worker"],
                input=encoded,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=FORMAT_TIMEOUT_SECONDS,
                check=False,
                shell=False,
                close_fds=True,
                cwd=worker_dir,
                env={
                    **os.environ,
                    "TMPDIR": worker_dir,
                    "TEMP": worker_dir,
                    "TMP": worker_dir,
                },
            )
        if completed.returncode != 0:
            return _result(code, "error")
        return _decode_worker_result(code, completed.stdout)
    except subprocess.TimeoutExpired:
        return _result(code, "timeout")
    except Exception:
        return _result(code, "error")


def _main() -> None:
    if sys.argv[1:] != ["--worker"]:
        raise SystemExit(64)
    source = sys.stdin.buffer.read(MAX_CODE_BYTES + 1)
    if len(source) > MAX_CODE_BYTES:
        payload = {"status": "unsafe"}
    else:
        payload = _format_in_worker(source.decode("utf-8"))
    sys.stdout.write(json.dumps(payload, ensure_ascii=True))


if __name__ == "__main__":
    _main()
