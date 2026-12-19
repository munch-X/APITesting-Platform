"""系统管理：用户、审计日志、工作台概览、界面配置与关于。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.config import settings
from app.core.errors import ConflictError, ValidationAppError
from app.core.response import ok, page
from app.core.safe import like_contains
from app.core.security import get_current_user, hash_password, require_admin, verify_password
from app.db.base import get_db
from app.db.models import AuditLog, SystemLog, SystemSetting, User
from app.repositories.base import CRUDBase

router = APIRouter(prefix="/system", tags=["系统管理"])
repo = CRUDBase[User, "UserIn", "UserUpdate"](User)

# 界面文案全部可配置：默认值只依赖 settings，页面不写死任何产品信息
BRANDING_FIELDS = (
    "app_name", "brand_title", "brand_subtitle", "brand_logo_text",
    "login_title", "login_subtitle", "login_tip", "demo_text",
    "demo_account", "demo_password", "demo_link_text", "footer_text",
)
BRANDING_KEY = "branding"
MAX_TEXT_LEN = 200


def _defaults() -> dict[str, str]:
    return {
        "app_name": settings.APP_NAME,
        "brand_title": "APITesting-Platform",
        "brand_subtitle": "接口自动化测试平台",
        "brand_logo_text": "ATP",
        "login_title": "APITesting-Platform",
        "login_subtitle": "接口自动化测试 · 流量录制 · 用例生成 · 自动执行",
        "login_tip": "",
        "demo_text": "",
        "demo_account": "",
        "demo_password": "",
        "demo_link_text": "",
        "footer_text": "",
    }


def get_branding(db: Session) -> dict[str, str]:
    """默认配置 + 数据库覆盖，保证任何字段都有值。"""
    result = _defaults()
    row = db.get(SystemSetting, BRANDING_KEY)
    if row and isinstance(row.value, dict):
        for key in BRANDING_FIELDS:
            if isinstance(row.value.get(key), str):
                result[key] = row.value[key]
    return result


class UserIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = ""
    role: str = Field("viewer", pattern="^(viewer|editor|admin)$")
    is_active: bool = True


class UserUpdate(BaseModel):
    display_name: str | None = None
    role: str | None = None
    is_active: bool | None = None
    password: str | None = None


@router.get("/users")
def list_users(
    paging: dict = Depends(pagination), keyword: str | None = None,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        keyword=keyword, keyword_fields=("username", "display_name"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page(
        [
            {
                "id": u.id, "username": u.username, "display_name": u.display_name,
                "role": u.role, "is_active": u.is_active, "last_login_at": u.last_login_at,
                "created_at": u.created_at,
            }
            for u in items
        ],
        total, paging["page"], paging["page_size"],
    )


@router.post("/users")
def create_user(
    payload: UserIn, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    if repo.count(db, username=payload.username):
        raise ConflictError("用户名已存在")
    data = payload.model_dump()
    data["password_hash"] = hash_password(data.pop("password"))
    obj = repo.create(db, data)
    from app.services import audit_service

    audit_service.record(
        db, "user.create", actor=user.username, resource_type="user",
        resource_id=obj.id, detail={"username": obj.username, "role": obj.role},
        ip=request.client.host if request.client else "",
    )
    return ok({"id": obj.id, "username": obj.username, "role": obj.role})


@router.put("/users/{user_id}")
def update_user(
    user_id: int, payload: UserUpdate, db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    obj = repo.get(db, user_id)
    data = payload.model_dump(exclude_unset=True)
    password = data.pop("password", None)
    if password:
        data["password_hash"] = hash_password(password)
    obj = repo.update(db, obj, data)
    return ok(
        {
            "id": obj.id, "username": obj.username, "display_name": obj.display_name,
            "role": obj.role, "is_active": obj.is_active,
        }
    )


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)
):
    if user_id == current.id:
        raise ConflictError("不能删除当前登录账号")
    repo.delete(db, repo.get(db, user_id))
    return ok(message="用户已删除")


@router.get("/audit-logs")
def audit_logs(
    paging: dict = Depends(pagination), action: str | None = None,
    actor: str | None = None, keyword: str | None = None,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action.like(like_contains(action), escape="\\"))
    if actor:
        query = query.filter(AuditLog.actor == actor)
    if keyword:
        query = query.filter(AuditLog.resource_id.like(like_contains(keyword), escape="\\"))
    total = query.count()
    rows = (
        query.order_by(AuditLog.created_at.desc())
        .offset((paging["page"] - 1) * paging["page_size"])
        .limit(paging["page_size"])
        .all()
    )
    return page(
        [
            {
                "id": r.id, "actor": r.actor, "action": r.action,
                "resource_type": r.resource_type, "resource_id": r.resource_id,
                "detail": r.detail, "ip": r.ip, "created_at": r.created_at,
            }
            for r in rows
        ],
        total, paging["page"], paging["page_size"],
    )


@router.get("/logs")
def system_logs(
    paging: dict = Depends(pagination), level: str | None = None,
    logger: str | None = None, keyword: str | None = None,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """运行日志：默认落库，管理员在系统管理页查看，无需再翻 logs/ 目录。"""
    query = db.query(SystemLog)
    if level:
        query = query.filter(SystemLog.level == level.upper())
    if logger:
        query = query.filter(SystemLog.logger.like(like_contains(logger), escape="\\"))
    if keyword:
        query = query.filter(SystemLog.message.like(like_contains(keyword), escape="\\"))
    total = query.count()
    rows = (
        query.order_by(SystemLog.created_at.desc(), SystemLog.id.desc())
        .offset((paging["page"] - 1) * paging["page_size"])
        .limit(paging["page_size"])
        .all()
    )
    return page(
        [
            {
                "id": r.id, "level": r.level, "logger": r.logger,
                "message": r.message, "context": r.context,
                "created_at": r.created_at,
            }
            for r in rows
        ],
        total, paging["page"], paging["page_size"],
    )


@router.delete("/logs")
def purge_system_logs(
    days: int = Query(default=7, ge=1, le=3650),
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """按保留期清理运行日志，防止 system_logs 无限增长。"""
    from app.services.log_service import purge

    return ok({"deleted": purge(db, days), "before_days": days})


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    from app.db.models import (
        ApiEndpoint, CaptureSession, ExecutionResult, HttpFlow,
        Project, TestCase, TestExecution,
    )
    from sqlalchemy import func

    def count(model) -> int:
        return int(
            db.query(func.count())
            .select_from(model)
            .filter(model.is_deleted.is_(False))
            .scalar() or 0
        )

    recent_executions = (
        db.query(TestExecution)
        .filter(TestExecution.is_deleted.is_(False))
        .order_by(TestExecution.created_at.desc())
        .limit(8)
        .all()
    )
    end_query = db.query(ApiEndpoint).filter(ApiEndpoint.is_deleted.is_(False))
    by_category = dict(
        end_query.with_entities(ApiEndpoint.category, func.count())
        .group_by(ApiEndpoint.category).all()
    )
    failed_by_endpoint = (
        db.query(ExecutionResult.endpoint_id, func.count())
        .filter(ExecutionResult.status.in_(["failed", "error"]), ExecutionResult.is_deleted.is_(False))
        .group_by(ExecutionResult.endpoint_id)
        .order_by(func.count().desc())
        .limit(5)
        .all()
    )
    return ok(
        {
            "counts": {
                "projects": count(Project),
                "capture_sessions": count(CaptureSession),
                "flows": count(HttpFlow),
                "endpoints": count(ApiEndpoint),
                "cases": count(TestCase),
                "executions": count(TestExecution),
            },
            "recent_executions": [
                {
                    "id": e.id, "execution_no": e.execution_no, "status": e.status,
                    "pass_rate": e.pass_rate, "total": e.total,
                    "failed": e.failed, "created_at": e.created_at,
                }
                for e in recent_executions
            ],
            "endpoint_categories": by_category,
            "top_failures": [
                {"endpoint_id": eid, "count": int(n)} for eid, n in failed_by_endpoint
            ],
        }
    )


@router.get("/config")
def public_config(_: User = Depends(get_current_user)) -> dict[str, Any]:
    """仅返回非敏感运行配置，令牌/密钥一律不暴露。"""
    return ok(
        {
            "app_name": settings.APP_NAME,
            "env": settings.ENV,
            "log_level": settings.LOG_LEVEL,
            "log_to_db": settings.LOG_TO_DB,
            "log_to_file": settings.LOG_TO_FILE,
            "log_dir": settings.LOG_DIR if settings.LOG_TO_FILE else "",
            "log_retention_days": settings.LOG_RETENTION_DAYS,
            "database_dialect": "PostgreSQL" if settings.is_postgres else "SQLite",
            "db_pool_size": settings.DB_POOL_SIZE,
            "db_max_overflow": settings.DB_MAX_OVERFLOW,
            "max_body_size": settings.MAX_BODY_SIZE,
            "capture_api_base": settings.CAPTURE_API_BASE or "自动推导",
            "allowed_target_hosts": settings.ALLOWED_TARGET_HOSTS,
            "token_expire_minutes": settings.ACCESS_TOKEN_EXPIRE_MINUTES,
            "ai_status": "enabled" if settings.AI_ENABLED else "offline",
            "ai_provider": settings.AI_PROVIDER if settings.AI_ENABLED else "",
            "ai_model": settings.AI_MODEL if settings.AI_ENABLED else "",
            "pipeline_target": {
                "name": settings.PIPELINE_TARGET_NAME,
                "base_url": settings.BZ_BASE_URL,
                "login_path": settings.PIPELINE_LOGIN_PATH,
                "biz_path": settings.PIPELINE_BIZ_PATH,
                "biz_headers": settings.PIPELINE_BIZ_HEADERS,
                "token_path": settings.PIPELINE_TOKEN_PATH,
                "credential_configured": bool(settings.BZ_USER and settings.BZ_PASSWORD),
            },
        }
    )


class BrandingUpdate(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)


@router.get("/branding")
def read_branding(db: Session = Depends(get_db)) -> dict[str, Any]:
    """公开：登录页与布局都要读取界面文案，因此不要求鉴权。

    demo_password 会随演示入口公开返回，故写入侧（update_branding）强制校验它
    不得是任何真实账号的凭据；此处不返回任何令牌/密钥/系统配置。
    """
    return ok(get_branding(db))


def _assert_demo_credentials(db: Session, values: dict[str, str]) -> None:
    """演示账号是公开信息：禁止误填真实管理员/平台用户凭据，避免公开泄露。"""
    demo_user = values.get("demo_account", "").strip()
    demo_password = values.get("demo_password", "")
    if not (demo_user or demo_password):
        return
    if demo_user == settings.DEFAULT_ADMIN_USERNAME:
        raise ValidationAppError("演示账号不能与默认管理员账号同名")
    if demo_password and demo_password == settings.DEFAULT_ADMIN_PASSWORD:
        raise ValidationAppError("演示密码不能与默认管理员密码相同")
    if demo_password:
        for user in db.query(User).filter(User.is_deleted.is_(False)).all():
            if verify_password(demo_password, user.password_hash):
                raise ValidationAppError("演示密码与某个平台用户密码相同，禁止公开该凭据")


@router.put("/branding")
def update_branding(
    payload: BrandingUpdate, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """管理员保存界面配置，写入数据库并记审计日志。"""
    unknown = set(payload.values) - set(BRANDING_FIELDS)
    if unknown:
        raise ValidationAppError(f"未知配置项：{', '.join(sorted(unknown))}")
    for key, value in payload.values.items():
        if len(value) > MAX_TEXT_LEN:
            raise ValidationAppError(f"{key} 不能超过 {MAX_TEXT_LEN} 个字符")
    # 与数据库现有值合并后再校验，防止「先填账号、后填真实密码」绕过
    merged_check = dict(get_branding(db))
    merged_check.update(payload.values)
    _assert_demo_credentials(db, merged_check)
    row = db.get(SystemSetting, BRANDING_KEY)
    if row is None:
        row = SystemSetting(key=BRANDING_KEY, value={})
        db.add(row)
    merged = dict(get_branding(db))
    merged.update(payload.values)
    row.value = {k: merged[k] for k in BRANDING_FIELDS}
    db.commit()
    from app.services import audit_service

    audit_service.record(
        db, "system.branding.update", actor=user.username, resource_type="system_setting",
        resource_id=BRANDING_KEY, detail={"fields": sorted(payload.values)},
        ip=request.client.host if request.client else "",
    )
    return ok(get_branding(db), message="界面配置已保存")


@router.get("/about")
def about(_: User = Depends(get_current_user)) -> dict[str, Any]:
    """技术栈与版本信息，集中放在系统管理的「关于」页。"""
    return ok(
        {
            "app_name": settings.APP_NAME,
            "version": "1.0.0",
            "env": settings.ENV,
            "stack": [
                {"layer": "后端框架", "name": "FastAPI", "note": "REST API / 统一异常与响应"},
                {"layer": "ORM / 迁移", "name": "SQLAlchemy 2.x + Alembic", "note": "模型即迁移事实来源"},
                {"layer": "数据库", "name": "PostgreSQL 16", "note": "QueuePool 连接池，兼容 SQLite"},
                {"layer": "流量采集", "name": "mitmproxy Addon", "note": "本地持久化队列 + 幂等上报"},
                {"layer": "执行引擎", "name": "HTTPX + Pytest 风格断言", "note": "参数关联 / 断言 / 报告"},
                {"layer": "前端", "name": "Vue 3 + TypeScript + Vite", "note": "Pinia / Vue Router"},
                {"layer": "UI 组件", "name": "Element Plus + ECharts", "note": "中文 locale"},
                {"layer": "鉴权", "name": "JWT + PBKDF2", "note": "RBAC 三级角色"},
            ],
        }
    )
