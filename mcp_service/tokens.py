"""MCP 访问令牌：只保存哈希，可命名、可过期、可撤销。"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from .jsonstore import StateFileError, read_state, write_json_atomic

# 令牌形如 dam_<12 位标识>_<密钥>；标识用于定位记录，密钥参与哈希比较。
_TOKEN_MARK = "dam"
_TOKEN_PREFIX = _TOKEN_MARK + "_"
_ID_PATTERN = re.compile(r"[0-9a-f]{12}")
_SECRET_BYTES = 32
# last_used_at 的写入频率上限，避免每次调用都改写状态文件。
_LAST_USED_WRITE_INTERVAL = 60
_LOCK = threading.RLock()


class TokenStoreError(RuntimeError):
    """令牌存储无法读取，或操作针对的令牌不存在。"""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public(record: dict[str, Any]) -> dict[str, Any]:
    return {key: record[key] for key in (
        "id", "name", "created_at", "expires_at", "revoked_at", "last_used_at",
    ) if key in record}


class TokenStore:
    def __init__(self, path: Path, *, clock=time.time):
        self.path = Path(path)
        self._clock = clock

    def _load(self) -> list[dict[str, Any]]:
        payload = read_state(self.path, label="访问令牌存储")
        if payload is None:
            return []
        records = payload.get("tokens") if isinstance(payload, dict) else None
        if not isinstance(records, list) or any(not isinstance(record, dict) or not record.get("hash") for record in records):
            raise StateFileError("访问令牌存储格式损坏，请修复文件或从备份恢复；未覆盖原文件。")
        return records

    def _save(self, records: list[dict[str, Any]]) -> None:
        write_json_atomic(self.path, {"tokens": records})

    def create(self, name: str, *, expires_at: float | None = None) -> dict[str, Any]:
        """Create a token; the clear-text value is returned exactly once."""
        clean_name = str(name or "").strip() or "未命名"
        if expires_at is not None and expires_at <= self._clock():
            raise TokenStoreError("过期时间必须晚于现在。")
        with _LOCK:
            token_id = secrets.token_hex(6)
            token = f"{_TOKEN_PREFIX}{token_id}_{secrets.token_hex(_SECRET_BYTES)}"
            record = {
                "id": token_id,
                "name": clean_name[:64],
                "hash": _hash(token),
                "created_at": self._clock(),
                "expires_at": expires_at,
                "revoked_at": None,
                "last_used_at": None,
            }
            self._save([*self._load(), record])
            return {"token": token, "record": _public(record)}

    def verify(self, presented: str) -> dict[str, Any] | None:
        """Return the public record of a valid token, else None."""
        parts = str(presented or "").split("_")
        if len(parts) != 3 or parts[0] != _TOKEN_MARK or not _ID_PATTERN.fullmatch(parts[1]):
            return None
        with _LOCK:
            records = self._load()
            record = next((item for item in records if item.get("id") == parts[1]), None)
            if record is None or not hmac.compare_digest(str(record.get("hash")), _hash(presented)):
                return None
            now = self._clock()
            if record.get("revoked_at") is not None:
                return None
            if record.get("expires_at") is not None and record["expires_at"] <= now:
                return None
            if record.get("last_used_at") is None or now - record["last_used_at"] >= _LAST_USED_WRITE_INTERVAL:
                record["last_used_at"] = now
                self._save(records)
            return _public(record)

    def list(self) -> list[dict[str, Any]]:
        with _LOCK:
            return [_public(record) for record in self._load()]

    def revoke(self, token_id: str) -> dict[str, Any]:
        with _LOCK:
            records = self._load()
            record = next((item for item in records if item.get("id") == token_id), None)
            if record is None:
                raise TokenStoreError("令牌不存在。")
            if record.get("revoked_at") is None:
                record["revoked_at"] = self._clock()
                self._save(records)
            return _public(record)

    def delete(self, token_id: str) -> None:
        with _LOCK:
            records = self._load()
            remaining = [item for item in records if item.get("id") != token_id]
            if len(remaining) != len(records):
                self._save(remaining)
