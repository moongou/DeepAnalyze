"""Private bounded verification evidence, separate from Hub business-success logs."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import tempfile
from threading import Lock, RLock


VERIFICATION_FILE = "hub_resource_verifications.json"
MAX_RECORDS = 100
MAX_STORE_BYTES = 512 * 1024
MAX_CHECKS = 12
MAX_TEXT_CHARS = 600
_STORE_LOCK = RLock()
_SLOT_LOCK = Lock()
_ACTIVE_ROOTS = frozenset()
_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}$")
_STATUS = frozenset({"passed", "partial", "failed"})
_TEXT_FIELDS = ("resource_name", "actual_model", "trace_id", "message", "suggestion", "error_code", "db_type")
_COUNT_FIELDS = ("latency_ms", "table_count", "row_count")
_CHECK_TEXT = ("stage", "message", "repair_hint", "code", "error_code", "trace_id", "resource_id")


class VerificationStoreError(ValueError):
    """Evidence could not be safely read or saved."""


class VerificationBusyError(RuntimeError):
    """Another verification still owns this account's slot."""


def _safe_text(value) -> str:
    text = value if isinstance(value, str) else ""
    text = re.sub(r"https?://\S+", "[地址已隐藏]", text, flags=re.IGNORECASE)
    text = re.sub(r"(?i)(?:password|passwd|api[_-]?key|token|authorization|access[_-]?key[_-]?secret)"
                  r"\s*[:=]\s*(?:Bearer\s+)?[^\s,;]+", "[凭据已隐藏]", text)
    text = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9_.-]+", "[凭据已隐藏]", text)
    return re.sub(r"[\x00-\x1f\x7f]", " ", text)[:MAX_TEXT_CHARS]


def _reference(value, *, empty=False) -> str:
    if empty and value == "":
        return ""
    if not isinstance(value, str) or not _REFERENCE.fullmatch(value):
        raise VerificationStoreError("验证记录的资源或任务标识无效。")
    return value


def _timestamp(value) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("missing timezone")
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (AttributeError, TypeError, ValueError):
        raise VerificationStoreError("验证记录的时间格式无效。") from None


def _identity(value) -> str:
    if not isinstance(value, str) or len(value) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise VerificationStoreError("验证记录的配置标识无效。")
    return value


def _count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 10**12:
        raise VerificationStoreError("验证记录的统计值无效。")
    return int(value)


def _check(raw) -> dict:
    if not isinstance(raw, dict) or raw.get("status") not in {*_STATUS, "skipped"}:
        raise VerificationStoreError("验证阶段记录无效。")
    fields = {key: _safe_text(raw[key]) for key in _CHECK_TEXT if key in raw}
    counts = {key: _count(raw[key]) for key in _COUNT_FIELDS if key in raw}
    return {**fields, **counts, "status": raw["status"]}


def safe_verification(raw: dict) -> dict:
    """Whitelist evidence metadata. Never copy prompts, SQL, rows or connection config."""
    if not isinstance(raw, dict) or raw.get("status") not in _STATUS:
        raise VerificationStoreError("验证状态无效。")
    checks = raw.get("checks", [])
    if not isinstance(checks, list) or len(checks) > MAX_CHECKS:
        raise VerificationStoreError("验证阶段数量无效。")
    identity = _identity(raw.get("configuration_identity", ""))
    fields = {key: _safe_text(raw[key]) for key in _TEXT_FIELDS if key in raw}
    counts = {key: _count(raw[key]) for key in (*_COUNT_FIELDS, "scanned_table_count") if key in raw}
    flags = {key: raw[key] for key in ("query_ok", "metadata_readable") if type(raw.get(key)) is bool}
    started = {"started_at": _timestamp(raw["started_at"])} if "started_at" in raw else {}
    return {"capability": _reference(raw.get("capability")), "task": _reference(raw.get("task", ""), empty=True),
            "resource_id": _reference(raw.get("resource_id", ""), empty=True),
            "configuration_identity": identity, "status": raw["status"],
            "tested_at": _timestamp(raw.get("tested_at")), "checks": [_check(item) for item in checks],
            **started, **fields, **counts, **flags}


def _path(root: Path) -> Path:
    root = Path(root)
    path = root / VERIFICATION_FILE
    if root.is_symlink() or path.is_symlink():
        raise VerificationStoreError("验证记录路径不可用，请检查账户存储。")
    return path


def _read(root: Path) -> list:
    path = _path(root)
    if not path.exists():
        return []
    try:
        if path.stat().st_size > MAX_STORE_BYTES:
            raise ValueError("store exceeds budget")
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("records") if isinstance(payload, dict) else None
        if not isinstance(records, list) or len(records) > MAX_RECORDS:
            raise ValueError("invalid store")
        return [safe_verification(record) for record in records]
    except (OSError, ValueError):
        raise VerificationStoreError("验证历史无法读取，请检查账户存储；原记录未改动。") from None


def _key(record) -> tuple:
    return tuple(record.get(key, "") for key in ("capability", "task", "resource_id", "configuration_identity"))


def read_verification(root, capability, task, resource_id, configuration_identity="") -> dict | None:
    wanted = (capability, task, resource_id, configuration_identity)
    with _STORE_LOCK:
        return next((record for record in _read(Path(root)) if _key(record) == wanted), None)


def _atomic_save(root: Path, records: list) -> None:
    path = _path(root)
    root.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"schema_version": 1, "records": records}, ensure_ascii=False, indent=2)
    if len(payload.encode("utf-8")) > MAX_STORE_BYTES:
        raise VerificationStoreError("验证历史超过存储限制。")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root,
                                         prefix=".hub-verify-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_verification(root, record) -> dict:
    safe = safe_verification(record)
    with _STORE_LOCK:
        previous = _read(Path(root))
        records = [safe, *(item for item in previous if _key(item) != _key(safe))][:MAX_RECORDS]
        while len(records) > 1 and len(json.dumps({"schema_version": 1, "records": records}, ensure_ascii=False, indent=2).encode("utf-8")) > MAX_STORE_BYTES:
            records = records[:-1]
        try:
            _atomic_save(Path(root), records)
        except OSError:
            raise VerificationStoreError("验证记录无法保存，请检查账户存储空间和权限。") from None
    return safe


@contextmanager
def verification_slot(root):
    """Hold inside the synchronous worker so cancelled HTTP waits keep the slot."""
    global _ACTIVE_ROOTS
    identity = str(Path(root).absolute())
    with _SLOT_LOCK:
        if identity in _ACTIVE_ROOTS:
            raise VerificationBusyError("当前账户已有验证正在执行，请等待完成后重试。")
        _ACTIVE_ROOTS = _ACTIVE_ROOTS | {identity}
    try:
        yield
    finally:
        with _SLOT_LOCK:
            _ACTIVE_ROOTS = _ACTIVE_ROOTS - {identity}
