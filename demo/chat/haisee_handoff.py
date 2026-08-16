"""One-time local handoff storage for tasks received from HaiSee."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
from secrets import token_urlsafe
from threading import Lock
from time import monotonic


_MAX_PROMPT_CHARS = 200_000
_HANDOFF_TTL_SECONDS = 10 * 60


@dataclass(frozen=True)
class HaiSeeHandoff:
    source_task_id: str
    title: str
    prompt: str
    expires_at: float


class HaiSeeHandoffStore:
    def __init__(self, ttl_seconds: int = _HANDOFF_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._items: dict[str, HaiSeeHandoff] = {}
        self._lock = Lock()

    def create(self, payload: dict) -> str:
        source_task_id = _required_text(payload, "source_task_id", 200)
        title = _required_text(payload, "title", 500)
        prompt = _required_text(payload, "prompt", _MAX_PROMPT_CHARS)
        handoff_id = token_urlsafe(32)
        handoff = HaiSeeHandoff(
            source_task_id=source_task_id,
            title=title,
            prompt=prompt,
            expires_at=monotonic() + self._ttl_seconds,
        )
        with self._lock:
            self._purge_expired()
            self._items[handoff_id] = handoff
        return handoff_id

    def get(self, handoff_id: str) -> HaiSeeHandoff | None:
        with self._lock:
            self._purge_expired()
            return self._items.get(handoff_id)

    def consume(self, handoff_id: str) -> bool:
        with self._lock:
            self._purge_expired()
            return self._items.pop(handoff_id, None) is not None

    def _purge_expired(self) -> None:
        now = monotonic()
        expired_ids = [key for key, value in self._items.items() if value.expires_at <= now]
        for key in expired_ids:
            self._items.pop(key, None)


def is_loopback_client(host: str | None) -> bool:
    if not host:
        return False
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"


def _required_text(payload: dict, field: str, max_length: int) -> str:
    value = str(payload.get(field) or "").strip()
    if not value:
        raise ValueError(f"{field}不能为空")
    if len(value) > max_length:
        raise ValueError(f"{field}超过长度限制")
    return value
