"""认证、密码加密、角色权限与采集插件令牌校验。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import ForbiddenError, TooManyRequestsError, UnauthorizedError
from app.db.base import get_db
from app.db.models import User

PBKDF2_ITERATIONS = 210_000
ROLE_RANK = {"viewer": 1, "editor": 2, "admin": 3}
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(dk).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_b64, hash_b64 = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), base64.b64decode(salt_b64), int(iterations)
        )
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False


def create_access_token(
    subject: str, role: str = "viewer", extra: dict[str, Any] | None = None
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
        "type": "access",
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        raise UnauthorizedError(f"令牌无效: {exc}") from exc
    if payload.get("type") != "access" or not payload.get("sub"):
        raise UnauthorizedError("令牌类型无效")
    return payload


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise UnauthorizedError("缺少 Authorization Bearer 令牌")
    payload = decode_token(credentials.credentials)
    user = (
        db.query(User)
        .filter(User.username == payload["sub"], User.is_deleted.is_(False))
        .first()
    )
    if user is None:
        raise UnauthorizedError("用户不存在")
    if not user.is_active:
        raise ForbiddenError("用户已被禁用")
    return user


def require_min_role(min_role: str) -> Callable[..., User]:
    def checker(user: User = Depends(get_current_user)) -> User:
        if ROLE_RANK.get(user.role, 0) < ROLE_RANK.get(min_role, 99):
            raise ForbiddenError(f"需要 {min_role} 或以上角色权限")
        return user

    return checker


require_editor = require_min_role("editor")
require_admin = require_min_role("admin")


def verify_capture_token(x_capture_token: str = Header(default="")) -> None:
    if not secrets.compare_digest(x_capture_token, settings.CAPTURE_API_TOKEN):
        raise UnauthorizedError("采集令牌无效")


class LoginRateLimiter:
    """进程内登录失败限流，缓解暴力破解（单实例部署；多实例建议换 Redis）。"""

    def __init__(self, max_attempts: int = 10, window: float = 60.0, lock: float = 300.0) -> None:
        self.max_attempts = max_attempts
        self.window = window
        self.lock_seconds = lock
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        from threading import Lock

        self._mutex = Lock()

    def check(self, key: str) -> None:
        import time

        now = time.monotonic()
        with self._mutex:
            until = self._locked_until.get(key, 0)
            if until > now:
                raise TooManyRequestsError(f"登录失败次数过多，请 {int(until - now)} 秒后重试")
            if until:
                self._locked_until.pop(key, None)
                self._failures.pop(key, None)

    def record_failure(self, key: str) -> None:
        import time

        now = time.monotonic()
        with self._mutex:
            attempts = [t for t in self._failures.get(key, []) if now - t < self.window]
            attempts.append(now)
            self._failures[key] = attempts
            if len(attempts) >= self.max_attempts:
                self._locked_until[key] = now + self.lock_seconds
                self._failures.pop(key, None)

    def reset(self, key: str) -> None:
        with self._mutex:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)


login_limiter = LoginRateLimiter()
