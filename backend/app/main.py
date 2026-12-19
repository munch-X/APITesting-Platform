"""应用入口：生命周期、异常处理、CORS、路由注册。"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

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
from app.core.logging import configure_logging, get_logger, shutdown_logging
from app.core.response import ok
from app.core.security import hash_password
from app.db.base import SessionLocal, engine, init_db
from app.db.models import User
from app.services.log_service import purge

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
    # 启动时按保留期清理运行日志，避免 system_logs 无限增长
    db = SessionLocal()
    try:
        purge(db)
    finally:
        db.close()
    bootstrap_admin()
    logger.info("平台启动完成 env=%s", settings.ENV)
    yield
    shutdown_logging()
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


def _resolve_frontend_dist() -> Path | None:
    raw = settings.FRONTEND_DIST.strip()
    # backend/app/main.py -> 项目根是 parents[2]
    base = Path(raw).expanduser() if raw else Path(__file__).resolve().parents[2] / "frontend" / "dist"
    return base if (base / "index.html").is_file() else None


_frontend_dist = _resolve_frontend_dist()


@app.get("/", tags=["系统"])
def root():
    # 单端口部署（dist 存在）时根路径直接进前端登录页；纯后端模式返回 API 信息
    if _frontend_dist is not None:
        return FileResponse(_frontend_dist / "index.html")
    return ok({"name": settings.APP_NAME, "docs": "/docs"})


# ─── 前端构建产物托管（tar.gz 单端口部署；开发模式无 dist 时自动跳过） ───
# 前端用 history 路由（/dashboard、/flows 等），因此未命中的非 API 路径一律回退 index.html。
_API_PREFIXES = ("api/", "docs", "redoc", "openapi.json")


class _SpaStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):  # type: ignore[override]
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and not path.startswith(_API_PREFIXES):
                return await super().get_response("index.html", scope)
            raise


if _frontend_dist is not None:
    # 挂在最后：/api、/docs、/health 等已注册路由优先匹配，其余交给 SPA
    app.mount("/", _SpaStaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
    logger.info("已托管前端构建产物：%s", _frontend_dist)
