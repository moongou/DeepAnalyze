"""管理页的首次设置、管理员口令与会话。"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

from .jsonstore import StateFileError, read_state, write_json_atomic

PBKDF2_ITERATIONS = 310_000
SESSION_TTL_SECONDS = 12 * 3600
SESSION_COOKIE = "da_mcp_admin"
SETUP_FILE = "setup.token"
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
# 登录失败限流：每个来源与全局在窗口内允许的失败次数。
_LOGIN_WINDOW_SECONDS = 60
_LOGIN_FAILURES_PER_SOURCE = 10
_LOGIN_FAILURES_TOTAL = 30
_LOCK = threading.RLock()


class AdminAuthError(RuntimeError):
    """口令、设置令牌或会话无效；消息可直接展示。"""


class LoginThrottled(AdminAuthError):
    """Too many recent failures; retry after the window."""


def _pbkdf2(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS).hex()


def _session_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _validate_password(password: Any) -> str:
    if not isinstance(password, str) or not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise AdminAuthError(f"口令长度须在 {MIN_PASSWORD_LENGTH}–{MAX_PASSWORD_LENGTH} 个字符之间。")
    return password


class AdminAuth:
    """State lives in ``service/admin.json``; the setup token in ``service/setup.token``."""

    def __init__(self, service_dir: Path, *, clock: Callable[[], float] = time.time):
        self.path = Path(service_dir) / "admin.json"
        self.setup_path = Path(service_dir) / SETUP_FILE
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._all_failures: deque[float] = deque()

    # ---- 状态文件 ----

    def _load(self) -> dict[str, Any]:
        payload = read_state(self.path, label="管理员账户状态")
        if payload is None:
            return {"password_hash": "", "salt": "", "sessions": {}}
        if (not isinstance(payload, dict) or not isinstance(payload.get("password_hash"), str)
                or not isinstance(payload.get("salt"), str) or not isinstance(payload.get("sessions"), dict)):
            raise StateFileError("管理员账户状态格式损坏，请修复文件或从备份恢复；未覆盖原文件。")
        return payload

    def _save(self, payload: dict[str, Any]) -> None:
        write_json_atomic(self.path, payload)

    def is_configured(self) -> bool:
        return bool(self._load()["password_hash"])

    def setup_token_path(self) -> Path:
        return self.setup_path

    def ensure_setup_token(self) -> str | None:
        """While no password is set, make sure the one-time setup token exists.

        Returns the token for the launcher to print, or None once a password exists
        (any leftover token file is then removed).
        """
        with _LOCK:
            if self.is_configured():
                self.setup_path.unlink(missing_ok=True)
                return None
            existing = self._read_setup_token()
            if existing:
                return existing
            token = secrets.token_urlsafe(24)
            write_json_atomic(self.setup_path, {"token": token, "created_at": self._clock()})
            return token

    def _read_setup_token(self) -> str:
        payload = read_state(self.setup_path, label="首次设置令牌")
        return str(payload.get("token") or "") if isinstance(payload, dict) else ""

    # ---- 首次设置与口令 ----

    def complete_setup(self, setup_token: str, password: Any) -> None:
        password = _validate_password(password)
        with _LOCK:
            if self.is_configured():
                raise AdminAuthError("管理员口令已经设置，请直接登录。")
            expected = self._read_setup_token()
            if not expected or not hmac.compare_digest(expected, str(setup_token or "")):
                raise AdminAuthError("首次设置令牌无效。")
            salt = secrets.token_bytes(16)
            self._save({"password_hash": _pbkdf2(password, salt), "salt": salt.hex(), "sessions": {}})
            self.setup_path.unlink(missing_ok=True)

    def verify_password(self, password: Any) -> bool:
        if not isinstance(password, str):
            return False
        payload = self._load()
        if not payload["password_hash"]:
            return False
        return hmac.compare_digest(payload["password_hash"], _pbkdf2(password, bytes.fromhex(payload["salt"])))

    def change_password(self, current_password: Any, new_password: Any) -> None:
        new_password = _validate_password(new_password)
        with _LOCK:
            if not self.verify_password(current_password):
                raise AdminAuthError("当前口令不正确。")
            salt = secrets.token_bytes(16)
            # 改口令后使全部会话失效。
            self._save({"password_hash": _pbkdf2(new_password, salt), "salt": salt.hex(), "sessions": {}})

    # ---- 登录限流 ----

    def _prune(self, now: float) -> None:
        for queue in (*self._failures.values(), self._all_failures):
            while queue and queue[0] <= now - _LOGIN_WINDOW_SECONDS:
                queue.popleft()

    def _throttled(self, source: str) -> bool:
        now = self._clock()
        self._prune(now)
        return len(self._failures.get(source, ())) >= _LOGIN_FAILURES_PER_SOURCE or len(self._all_failures) >= _LOGIN_FAILURES_TOTAL

    def login(self, password: Any, source: str = "") -> str:
        """Return a new session token."""
        with _LOCK:
            if self._throttled(source):
                raise LoginThrottled("登录失败次数过多，请一分钟后再试。")
            if not self.verify_password(password):
                now = self._clock()
                self._failures.setdefault(source, deque()).append(now)
                self._all_failures.append(now)
                if self._throttled(source):
                    raise LoginThrottled("登录失败次数过多，请一分钟后再试。")
                raise AdminAuthError("口令不正确。")
            payload = self._load()
            token = secrets.token_urlsafe(32)
            now = self._clock()
            sessions = {
                key: value for key, value in payload["sessions"].items()
                if isinstance(value, dict) and float(value.get("expires_at") or 0) > now
            }
            sessions[_session_hash(token)] = {"created_at": now, "expires_at": now + SESSION_TTL_SECONDS}
            self._save({**payload, "sessions": sessions})
            return token

    def verify_session(self, token: str) -> bool:
        """Check a session and slide its expiry while it stays in use."""
        if not token:
            return False
        with _LOCK:
            payload = self._load()
            now = self._clock()
            session = payload["sessions"].get(_session_hash(token))
            if not isinstance(session, dict) or float(session.get("expires_at") or 0) <= now:
                return False
            if float(session["expires_at"]) - now < SESSION_TTL_SECONDS / 2:
                session["expires_at"] = now + SESSION_TTL_SECONDS
                self._save(payload)
            return True

    def revoke_session(self, token: str) -> None:
        with _LOCK:
            payload = self._load()
            if payload["sessions"].pop(_session_hash(token), None) is not None:
                self._save(payload)

    def session_count(self) -> int:
        with _LOCK:
            now = self._clock()
            return sum(
                1 for value in self._load()["sessions"].values()
                if isinstance(value, dict) and float(value.get("expires_at") or 0) > now
            )
