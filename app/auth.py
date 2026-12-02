from __future__ import annotations

import base64
import hashlib
import hmac
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.database import get_user_by_id

_PASSWORD_N = 2**14
_PASSWORD_R = 8
_PASSWORD_P = 1
_PASSWORD_DKLEN = 64
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

# Per-process login throttling. Production deployments should also rate-limit
# /login at the reverse proxy because this in-memory limiter is not shared by workers.
_attempt_lock = threading.Lock()
_failed_attempts: dict[str, deque[float]] = defaultdict(deque)
_LOGIN_WINDOW_SECONDS = 15 * 60
_MAX_FAILED_ATTEMPTS = 5


def validate_username(username: str) -> str:
    normalized = (username or "").strip()
    if not _USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError("Tên đăng nhập phải có 3–32 ký tự, chỉ gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang.")
    return normalized


def validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Mật khẩu phải có ít nhất 12 ký tự.")
    if len(password) > 128:
        raise ValueError("Mật khẩu không được vượt quá 128 ký tự.")


def hash_password(password: str) -> str:
    validate_password(password)
    salt = __import__("secrets").token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_PASSWORD_N,
        r=_PASSWORD_R,
        p=_PASSWORD_P,
        dklen=_PASSWORD_DKLEN,
    )
    return "scrypt${}${}${}${}${}".format(
        _PASSWORD_N,
        _PASSWORD_R,
        _PASSWORD_P,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt_text, digest_text = encoded.split("$", 5)
        if algorithm != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, MemoryError):
        return False


def login_is_throttled(client_key: str) -> bool:
    now = time.monotonic()
    with _attempt_lock:
        attempts = _failed_attempts[client_key]
        while attempts and now - attempts[0] > _LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        return len(attempts) >= _MAX_FAILED_ATTEMPTS


def record_login_failure(client_key: str) -> None:
    now = time.monotonic()
    with _attempt_lock:
        attempts = _failed_attempts[client_key]
        while attempts and now - attempts[0] > _LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        attempts.append(now)


def clear_login_failures(client_key: str) -> None:
    with _attempt_lock:
        _failed_attempts.pop(client_key, None)


def get_current_user(request: Request) -> dict:
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        raise HTTPException(status_code=401, detail="Bạn cần đăng nhập để sử dụng chức năng này.")
    user = get_user_by_id(user_id)
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không còn hợp lệ. Vui lòng đăng nhập lại.")
    return user


def verify_csrf(request: Request) -> None:
    expected = request.session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token", "")
    if not expected or not provided or not hmac.compare_digest(str(expected), provided):
        raise HTTPException(status_code=403, detail="Yêu cầu không hợp lệ. Vui lòng tải lại trang và thử lại.")
