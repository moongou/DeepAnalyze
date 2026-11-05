"""Bound generated report names without changing report content or explicit paths."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re


REPORT_FILENAME_STEM_MAX_BYTES = 180
REPORT_PATH_COMPONENT_MAX_BYTES = 255
_TRUNCATION_DIGEST_LENGTH = 10
_DEFAULT_STEM = "analysis_report"


def safe_report_filename_stem(
    title: str, fallback: str = _DEFAULT_STEM, max_bytes: int = REPORT_FILENAME_STEM_MAX_BYTES
) -> str:
    """Reserve bytes for timestamps/extensions and distinguish truncated titles."""
    if not _TRUNCATION_DIGEST_LENGTH + 2 <= max_bytes <= REPORT_PATH_COMPONENT_MAX_BYTES:
        raise ValueError("Report filename stem byte limit is invalid")
    safe = re.sub(r"[^\w\-_.]+", "_", str(title or "")).strip("._")
    if not safe:
        safe = re.sub(r"[^\w\-_.]+", "_", str(fallback or "")).strip("._") or _DEFAULT_STEM
    encoded = safe.encode("utf-8")
    if len(encoded) <= max_bytes:
        return safe
    digest = hashlib.sha256(encoded).hexdigest()[:_TRUNCATION_DIGEST_LENGTH]
    prefix_bytes = max_bytes - _TRUNCATION_DIGEST_LENGTH - 1
    prefix = encoded[:prefix_bytes].decode("utf-8", errors="ignore").rstrip("._")
    return f"{prefix}_{digest}"


def validate_report_output_path(output_path: str | Path) -> str | Path:
    """Reject impossible explicit names before IO, keeping caller references intact."""
    raw_path = os.fspath(output_path)
    invalid_message = "报告文件名包含无效字符，请重新命名后生成。"
    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
        raise ValueError(invalid_message)
    try:
        components = tuple(part.encode("utf-8") for part in Path(raw_path).parts)
    except UnicodeEncodeError as exc:
        raise ValueError(invalid_message) from exc
    if any(len(part) > REPORT_PATH_COMPONENT_MAX_BYTES for part in components):
        raise ValueError("报告文件名或目录名超过 255 个 UTF-8 字节，请缩短后重新生成。")
    return output_path
