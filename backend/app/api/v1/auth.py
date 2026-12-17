"""认证：登录、当前用户、修改密码。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import UnauthorizedError, ValidationAppError
from app.core.response import ok
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    login_limiter,
    verify_password,
)
from app.db.base import get_db
from app.db.models import AuditLog, User

router = APIRouter(prefix="/auth", tags=["认证"])


class LoginIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class PasswordIn(BaseModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)


@router.post("/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    limit_key = f"{client_ip}:{payload.username}"
    login_limiter.check(limit_key)
    user = (
        db.query(User)
        .filter(User.username == payload.username, User.is_deleted.is_(False))
        .first()
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        login_limiter.record_failure(limit_key)
        raise UnauthorizedError("用户名或密码错误")
    if not user.is_active:
        raise UnauthorizedError("用户已被禁用")
    login_limiter.reset(limit_key)
    from app.db.base import utcnow

    user.last_login_at = utcnow()
    db.add(user)
    db.add(
        AuditLog(
            actor=user.username,
            action="login",
            resource_type="user",
            resource_id=str(user.id),
            ip=request.client.host if request.client else "",
        )
    )
    db.commit()
    token = create_access_token(user.username, user.role)
    return ok(
        {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": 86400,
            "user": {
                "id": user.id,
                "username": user.username,
                "display_name": user.display_name,
                "role": user.role,
            },
        }
    )


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return ok(
        {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "last_login_at": user.last_login_at,
        }
    )


@router.post("/change-password")
def change_password(
    payload: PasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    if not verify_password(payload.old_password, user.password_hash):
        raise ValidationAppError("原密码错误")
    user.password_hash = hash_password(payload.new_password)
    db.add(user)
    db.commit()
    return ok(message="密码已修改")
