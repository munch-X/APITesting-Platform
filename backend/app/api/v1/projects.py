"""项目管理：CRUD + 分页筛选排序 + 审计。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.errors import ConflictError
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import Project, User
from app.repositories.base import CRUDBase
from app.schemas.common import ORMModel
from app.services import audit_service

router = APIRouter(prefix="/projects", tags=["项目管理"])
repo = CRUDBase[Project, "ProjectIn", "ProjectUpdate"](Project)


class ProjectIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    owner: str = ""
    status: str = "active"


class ProjectUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=128)
    description: str | None = None
    owner: str | None = None
    status: str | None = None


class ProjectOut(ORMModel):
    id: int
    code: str
    name: str
    description: str
    owner: str
    status: str
    created_at: datetime
    updated_at: datetime


@router.get("")
def list_projects(
    paging: dict = Depends(pagination),
    keyword: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db,
        page=paging["page"],
        page_size=paging["page_size"],
        filters={"status": status},
        keyword=keyword,
        keyword_fields=("code", "name", "owner"),
        sort_by=paging["sort_by"],
        order=paging["order"],
    )
    return page([ProjectOut.model_validate(i).model_dump() for i in items], total, paging["page"], paging["page_size"])


@router.post("")
def create_project(
    payload: ProjectIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    if repo.count(db, code=payload.code):
        raise ConflictError(f"项目编码 {payload.code} 已存在")
    obj = repo.create(db, payload)
    audit_service.record(
        db, "project.create", actor=user.username, resource_type="project",
        resource_id=obj.id, detail={"code": obj.code, "name": obj.name},
        ip=request.client.host if request.client else "",
    )
    return ok(ProjectOut.model_validate(obj).model_dump())


@router.get("/{project_id}")
def get_project(
    project_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    return ok(ProjectOut.model_validate(repo.get(db, project_id)).model_dump())


@router.put("/{project_id}")
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    obj = repo.get(db, project_id)
    changed = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    obj = repo.update(db, obj, changed)
    audit_service.record(
        db, "project.update", actor=user.username, resource_type="project",
        resource_id=obj.id, detail=changed, ip=request.client.host if request.client else "",
    )
    return ok(ProjectOut.model_validate(obj).model_dump())


@router.delete("/{project_id}")
def delete_project(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    obj = repo.get(db, project_id)
    repo.delete(db, obj)
    audit_service.record(
        db, "project.delete", actor=user.username, resource_type="project",
        resource_id=project_id, ip=request.client.host if request.client else "",
    )
    return ok(message="项目已删除")
