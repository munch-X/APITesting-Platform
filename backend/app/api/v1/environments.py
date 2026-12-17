"""环境管理：环境 CRUD + 变量/Token 配置。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import Environment, Project, User, Variable
from app.repositories.base import CRUDBase
from app.schemas.common import ORMModel
from app.services import audit_service

router = APIRouter(prefix="/environments", tags=["环境管理"])
repo = CRUDBase[Environment, "EnvironmentIn", "EnvironmentUpdate"](Environment)


class EnvironmentIn(BaseModel):
    project_id: int
    name: str = Field(..., min_length=1, max_length=64)
    base_url: str = ""
    description: str = ""
    is_default: bool = False
    variables: dict[str, Any] = Field(default_factory=dict)

    @field_validator("base_url")
    @classmethod
    def check_url(cls, v: str) -> str:
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return v


class EnvironmentUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    description: str | None = None
    is_default: bool | None = None
    variables: dict[str, Any] | None = None


class EnvironmentOut(ORMModel):
    id: int
    project_id: int
    name: str
    base_url: str
    description: str
    is_default: bool
    variables: dict[str, Any]
    created_at: datetime
    updated_at: datetime


@router.get("")
def list_environments(
    paging: dict = Depends(pagination),
    project_id: int | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={"project_id": project_id}, keyword=keyword,
        keyword_fields=("name", "base_url"), sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([EnvironmentOut.model_validate(i).model_dump() for i in items], total,
                paging["page"], paging["page_size"])


@router.post("")
def create_environment(
    payload: EnvironmentIn, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    if db.get(Project, payload.project_id) is None:
        raise NotFoundError("项目不存在")
    if repo.count(db, project_id=payload.project_id, name=payload.name):
        raise ConflictError("该项目下环境名称已存在")
    if payload.is_default:
        db.query(Environment).filter(
            Environment.project_id == payload.project_id, Environment.is_default.is_(True)
        ).update({Environment.is_default: False})
    obj = repo.create(db, payload)
    audit_service.record(db, "environment.create", actor=user.username,
                         resource_type="environment", resource_id=obj.id,
                         ip=request.client.host if request.client else "")
    return ok(EnvironmentOut.model_validate(obj).model_dump())


@router.get("/{env_id}")
def get_environment(env_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return ok(EnvironmentOut.model_validate(repo.get(db, env_id)).model_dump())


@router.put("/{env_id}")
def update_environment(
    env_id: int, payload: EnvironmentUpdate, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    obj = repo.get(db, env_id)
    changed = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if changed.get("is_default"):
        db.query(Environment).filter(
            Environment.project_id == obj.project_id, Environment.is_default.is_(True)
        ).update({Environment.is_default: False})
    obj = repo.update(db, obj, changed)
    audit_service.record(db, "environment.update", actor=user.username,
                         resource_type="environment", resource_id=env_id, detail=changed)
    return ok(EnvironmentOut.model_validate(obj).model_dump())


@router.delete("/{env_id}")
def delete_environment(
    env_id: int, db: Session = Depends(get_db), user: User = Depends(require_editor)
):
    repo.delete(db, repo.get(db, env_id))
    audit_service.record(db, "environment.delete", actor=user.username,
                         resource_type="environment", resource_id=env_id)
    return ok(message="环境已删除")


# ─── 环境变量（独立表，支持敏感值标记） ──────────────────────────
class VariableIn(BaseModel):
    scope: str = "global"
    ref_id: int = 0
    name: str = Field(..., min_length=1, max_length=128)
    value: str = ""
    is_secret: bool = False
    description: str = ""


class VariableOut(ORMModel):
    id: int
    scope: str
    ref_id: int
    name: str
    value: str
    is_secret: bool
    description: str


@router.get("/variables/list")
def list_variables(
    scope: str = "global", ref_id: int | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(Variable).filter(
        Variable.is_deleted.is_(False), Variable.scope == scope
    )
    if ref_id is not None:
        query = query.filter(Variable.ref_id == ref_id)
    rows = query.order_by(Variable.name).all()
    data = []
    for r in rows:
        d = VariableOut.model_validate(r).model_dump()
        if r.is_secret:
            d["value"] = "******"
        data.append(d)
    return ok(data)


@router.post("/variables")
def upsert_variable(
    payload: VariableIn, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    existing = (
        db.query(Variable)
        .filter(
            Variable.scope == payload.scope,
            Variable.name == payload.name,
            Variable.ref_id == payload.ref_id,
            Variable.is_deleted.is_(False),
        )
        .first()
    )
    if existing:
        for k, v in payload.model_dump().items():
            setattr(existing, k, v)
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return ok(VariableOut.model_validate(existing).model_dump())
    obj = Variable(**payload.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return ok(VariableOut.model_validate(obj).model_dump())


@router.delete("/variables/{var_id}")
def delete_variable(
    var_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    obj = db.get(Variable, var_id)
    if obj is None:
        raise NotFoundError("变量不存在")
    obj.is_deleted = True
    db.add(obj)
    db.commit()
    return ok(message="变量已删除")
