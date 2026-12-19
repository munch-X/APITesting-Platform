"""应用端管理：Web / Android / iOS / 微信小程序 / H5 / 其他。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.errors import ConflictError, NotFoundError
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import Application, Project, User
from app.repositories.base import CRUDBase
from app.schemas.common import ORMModel
from app.services import client_profiles as client_profile_service

router = APIRouter(prefix="/applications", tags=["应用端管理"])
repo = CRUDBase[Application, "ApplicationIn", "ApplicationUpdate"](Application)
APP_TYPES = {"web", "android", "ios", "miniapp", "h5", "other"}


class ApplicationIn(BaseModel):
    project_id: int
    name: str = Field(..., min_length=1, max_length=128)
    app_type: str = Field(..., description="web/android/ios/miniapp/h5/other")
    package_name: str = ""
    description: str = ""

    def to_orm(self) -> dict:
        return self.model_dump()


class ApplicationUpdate(BaseModel):
    name: str | None = None
    app_type: str | None = None
    package_name: str | None = None
    description: str | None = None


class ApplicationOut(ORMModel):
    id: int
    project_id: int
    name: str
    app_type: str
    package_name: str
    description: str
    created_at: datetime


@router.get("")
def list_applications(
    paging: dict = Depends(pagination),
    project_id: int | None = None,
    app_type: str | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={"project_id": project_id, "app_type": app_type},
        keyword=keyword, keyword_fields=("name", "package_name"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([ApplicationOut.model_validate(i).model_dump() for i in items], total,
                paging["page"], paging["page_size"])


@router.post("")
def create_application(
    payload: ApplicationIn, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    if db.get(Project, payload.project_id) is None:
        raise NotFoundError("项目不存在")
    if payload.app_type not in APP_TYPES:
        raise ConflictError(f"应用端类型必须是 {sorted(APP_TYPES)} 之一")
    if repo.count(db, project_id=payload.project_id, name=payload.name):
        raise ConflictError("该项目下应用端名称已存在")
    obj = repo.create(db, payload.to_orm())
    return ok(ApplicationOut.model_validate(obj).model_dump())


@router.get("/client-profiles")
def client_profiles(_: User = Depends(get_current_user)):
    """返回各端（Web/Android/iOS/小程序/H5）的默认请求头与接入指引，供前端复用。"""
    return ok({"client_types": list(APP_TYPES), "profiles": client_profile_service.catalog()})


@router.get("/client-profiles/{client_type}/setup")
def client_setup_guide(client_type: str, proxy: str = "", _: User = Depends(get_current_user)):
    """按端型返回代理配置、CA 证书与注意事项的完整步骤。"""
    return ok(client_profile_service.setup_guide(client_type, proxy))


@router.get("/{app_id}")
def get_application(app_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return ok(ApplicationOut.model_validate(repo.get(db, app_id)).model_dump())


@router.put("/{app_id}")
def update_application(
    app_id: int, payload: ApplicationUpdate, db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    obj = repo.get(db, app_id)
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if data.get("app_type") and data["app_type"] not in APP_TYPES:
        raise ConflictError("应用端类型非法")
    return ok(ApplicationOut.model_validate(repo.update(db, obj, data)).model_dump())


@router.delete("/{app_id}")
def delete_application(app_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    repo.delete(db, repo.get(db, app_id))
    return ok(message="应用端已删除")
