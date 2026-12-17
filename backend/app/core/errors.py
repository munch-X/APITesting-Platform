"""统一异常处理。所有业务错误都继承 AppError，由全局处理器转成统一响应。"""
from __future__ import annotations

from typing import Any

import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

logger = logging.getLogger("app.errors")


class AppError(Exception):
    def __init__(
        self, message: str, code: int = 400, http_status: int = 400, detail: Any = None
    ) -> None:
        self.message = message
        self.code = code
        self.http_status = http_status
        self.detail = detail
        super().__init__(message)


class NotFoundError(AppError):
    def __init__(self, message: str = "资源不存在") -> None:
        super().__init__(message, code=404, http_status=404)


class ConflictError(AppError):
    def __init__(self, message: str = "资源已存在") -> None:
        super().__init__(message, code=409, http_status=409)


class ForbiddenError(AppError):
    def __init__(self, message: str = "无权限执行该操作") -> None:
        super().__init__(message, code=403, http_status=403)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "认证失败或令牌已过期") -> None:
        super().__init__(message, code=401, http_status=401)


class ValidationAppError(AppError):
    def __init__(self, message: str, detail: Any = None) -> None:
        super().__init__(message, code=422, http_status=422, detail=detail)


class TooManyRequestsError(AppError):
    def __init__(self, message: str = "请求过于频繁，请稍后再试") -> None:
        super().__init__(message, code=429, http_status=429)


def error_payload(code: int, message: str, detail: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "detail": detail, "data": None}


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content=error_payload(exc.code, exc.message, exc.detail),
    )


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {"loc": list(e.get("loc", [])), "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    return JSONResponse(
        status_code=422, content=error_payload(422, "请求参数校验失败", errors)
    )


async def integrity_error_handler(_: Request, exc: IntegrityError) -> JSONResponse:
    # 数据库原始异常常包含完整 SQL、参数值甚至凭据，只写日志，不回显给客户端。
    logger.warning("数据完整性冲突: %s", exc)
    return JSONResponse(
        status_code=409, content=error_payload(409, "数据冲突或违反唯一约束")
    )


async def sqlalchemy_error_handler(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("数据库操作失败: %s", exc)
    return JSONResponse(status_code=500, content=error_payload(500, "数据库操作失败"))


async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常: %s", exc)
    return JSONResponse(status_code=500, content=error_payload(500, "服务器内部错误"))
