"""应用入口：生命周期、异常处理、CORS、路由注册。"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.v1 import (
    ai, applications, auth, capture, cases, debug, endpoints, environments,
    executions, flows, pipelines, projects, reports, scenarios, suites, system,
)
from app.config import settings
from app.core.errors import (
    AppError,
    app_error_handler,
    integrity_error_handler,
    sqlalchemy_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from app.core.logging import configure_logging, get_logger
from app.core.response import ok
from app.core.security import hash_password
from app.db.base import SessionLocal, engine, init_db
from app.db.models import User

logger = get_logger(__name__)


def bootstrap_admin() -> None:
    """首次启动按环境变量创建管理员账号，不硬编码密码。"""
    db = SessionLocal()
    try:
        exists = (
            db.query(User)
            .filter(User.username == settings.DEFAULT_ADMIN_USERNAME)
            .first()
        )
        if exists is None:
            db.add(
                User(
                    username=settings.DEFAULT_ADMIN_USERNAME,
                    password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                    display_name=settings.DEFAULT_ADMIN_USERNAME,
                    role="admin",
                )
            )
            db.commit()
            logger.warning(
                "已创建默认管理员 %s；生产环境请立即修改密码",
                settings.DEFAULT_ADMIN_USERNAME,
            )
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging(settings.LOG_LEVEL)
    settings.validate_runtime_security()
    init_db()
    bootstrap_admin()
    logger.info("平台启动完成 env=%s", settings.ENV)
    yield
    engine.dispose()


app = FastAPI(
    title=settings.APP_NAME,
    description=f"{settings.APP_NAME} API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# CORS_ORIGINS 含 "*" 时不能直接用 allow_origins=["*"]（与 allow_credentials 互斥），
# 改用 allow_origin_regex 放行任意来源；此时强制关闭凭据，避免任意站点携带 Cookie 读取数据。
# 本平台用 Authorization: Bearer，不依赖 Cookie，因此关闭凭据不影响本机/局域网访问。
_cors_open = "*" in settings.CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if _cors_open else settings.CORS_ORIGINS,
    allow_origin_regex=".*" if _cors_open else None,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """基础安全响应头：禁 MIME 嗅探、禁嵌套、禁引用泄露、含令牌响应禁缓存。"""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.headers.get("authorization"):
        response.headers["Cache-Control"] = "no-store"
    return response

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(IntegrityError, integrity_error_handler)
app.add_exception_handler(SQLAlchemyError, sqlalchemy_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)

API_PREFIX = "/api/v1"
for module in (
    auth, projects, environments, applications, capture, flows, endpoints,
    debug, cases, scenarios, suites, executions, reports, ai, system, pipelines,
):
    app.include_router(module.router, prefix=API_PREFIX)


@app.get("/health", tags=["系统"])
def health():
    return ok({"status": "up", "version": "1.0.0", "env": settings.ENV})


@app.get("/", tags=["系统"])
def root():
    return ok({"name": settings.APP_NAME, "docs": "/docs"})
