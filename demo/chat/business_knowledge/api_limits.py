"""Bounded request bodies and thread-safe, process-local knowledge API quotas."""

from dataclasses import dataclass
from threading import Lock
import time
from typing import Callable, Dict, Tuple

from fastapi import HTTPException
from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


MAX_FILES_PER_BATCH = 20
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_REQUEST_BYTES = 64 * 1024 * 1024
# Historical exports were raw SQLite copies and can exceed 512 MiB.  Current
# exports use gzip, but retain enough room to restore a previous raw backup.
MAX_RESTORE_BYTES = 2 * 1024 * 1024 * 1024
MAX_FORM_FIELD_BYTES = 64 * 1024
MAX_SETTINGS_BYTES = 4096
READ_REQUESTS_PER_MINUTE = 240
IMPORT_REQUESTS_PER_MINUTE = 120
MAX_RATE_KEYS = 2048
RATE_WINDOW_SECONDS = 60
BODY_TOO_LARGE = "上传请求超过大小限制，请减少本批文件数量。"
KNOWLEDGE_PREFIXES = (
    "/api/business-knowledge", "/v1/business-knowledge",
    "/api/table-descriptions", "/v1/table-descriptions",
)


class BodyTooLarge(MultiPartException):
    """A multipart-compatible exception so open upload spools are closed."""


def make_rate_limiter() -> Callable[[str, int], None]:
    lock = Lock()
    buckets: Dict[str, Tuple[float, int]] = {}

    def check(key: str, limit: int) -> None:
        nonlocal buckets
        now = time.monotonic()
        with lock:
            active = {name: value for name, value in buckets.items() if value[0] > now}
            expires, count = active.get(key, (now + RATE_WINDOW_SECONDS, 0))
            buckets = active
            if count >= limit or (key not in active and len(active) >= MAX_RATE_KEYS):
                raise HTTPException(
                    429, "请求较频繁，请稍后重试。",
                    headers={"Retry-After": str(max(1, int(expires - now) + 1))},
                )
            buckets = {**active, key: (expires, count + 1)}

    return check


def _declared_body_error(scope: Scope, maximum: int):
    lengths = tuple(value for key, value in scope.get("headers", ()) if key.lower() == b"content-length")
    if not lengths:
        return None
    try:
        if len(set(lengths)) > 1 or len(lengths[0]) > 20:
            raise ValueError("ambiguous length")
        size = int(lengths[0])
        if size < 0:
            raise ValueError("negative length")
    except ValueError:
        return JSONResponse({"detail": "请求长度格式无效。"}, status_code=400)
    if size > maximum:
        return JSONResponse({"detail": BODY_TOO_LARGE}, status_code=413)
    return None


@dataclass(frozen=True)
class BusinessKnowledgeBodyLimitMiddleware:
    """Count actual ASGI body bytes, including chunked multipart requests."""

    app: ASGIApp

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        protected = any(path == prefix or path.startswith(prefix + "/") for prefix in KNOWLEDGE_PREFIXES)
        if scope["type"] != "http" or not protected:
            await self.app(scope, receive, send)
            return
        restoring = path.rstrip("/").endswith("/restore")
        error = _declared_body_error(scope, MAX_RESTORE_BYTES if restoring else MAX_REQUEST_BYTES)
        if error is not None:
            await error(scope, receive, send)
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                maximum = MAX_RESTORE_BYTES if restoring else MAX_REQUEST_BYTES
                if received > maximum:
                    raise BodyTooLarge(BODY_TOO_LARGE)
            return message

        try:
            await self.app(scope, limited_receive, send)
        except BodyTooLarge:
            await JSONResponse({"detail": BODY_TOO_LARGE}, status_code=413)(scope, receive, send)
