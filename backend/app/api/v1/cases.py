"""测试用例管理：CRUD、从接口资产生成、预期确认。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import TestCase, User
from app.repositories.base import CRUDBase
from app.schemas.common import ORMModel
from app.services import case_service

router = APIRouter(prefix="/cases", tags=["测试用例"])
repo = CRUDBase[TestCase, "CaseIn", "CaseUpdate"](TestCase)


class CaseIn(BaseModel):
    project_id: int | None = None
    endpoint_id: int | None = None
    name: str = Field(..., min_length=1, max_length=255)
    case_no: str | None = None
    precondition: str = ""
    method: str = "GET"
    path: str = ""
    request_config: dict[str, Any] = Field(default_factory=dict)
    expected_status: int | None = None
    expected_response: str = ""
    assertions: list[dict[str, Any]] = Field(default_factory=list)
    priority: str = Field("P2", pattern="^(P0|P1|P2|P3)$")
    case_type: str = "normal"
    expected_confirmed: bool = False
    enabled: bool = True
    notes: str = ""


class CaseUpdate(BaseModel):
    name: str | None = None
    precondition: str | None = None
    method: str | None = None
    path: str | None = None
    request_config: dict[str, Any] | None = None
    expected_status: int | None = None
    expected_response: str | None = None
    assertions: list[dict[str, Any]] | None = None
    priority: str | None = None
    case_type: str | None = None
    expected_confirmed: bool | None = None
    enabled: bool | None = None
    notes: str | None = None


class CaseOut(ORMModel):
    id: int
    case_no: str
    project_id: int | None
    endpoint_id: int | None
    name: str
    precondition: str
    method: str
    path: str
    request_config: dict[str, Any]
    expected_status: int | None
    expected_response: str
    assertions: list[dict[str, Any]]
    priority: str
    case_type: str
    expected_confirmed: bool
    enabled: bool
    source: str
    ai_reviewed: bool
    notes: str
    created_at: datetime


@router.get("")
def list_cases(
    paging: dict = Depends(pagination),
    project_id: int | None = None,
    endpoint_id: int | None = None,
    case_type: str | None = None,
    priority: str | None = None,
    enabled: bool | None = None,
    expected_confirmed: bool | None = None,
    source: str | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={
            "project_id": project_id, "endpoint_id": endpoint_id, "case_type": case_type,
            "priority": priority, "enabled": enabled,
            "expected_confirmed": expected_confirmed, "source": source,
        },
        keyword=keyword, keyword_fields=("case_no", "name", "path", "notes"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([CaseOut.model_validate(i).model_dump() for i in items], total,
                paging["page"], paging["page_size"])


@router.get("/stats")
def case_stats(
    project_id: int | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    from sqlalchemy import func

    query = db.query(TestCase).filter(TestCase.is_deleted.is_(False))
    if project_id:
        query = query.filter(TestCase.project_id == project_id)
    return ok(
        {
            "total": query.count(),
            "enabled": query.filter(TestCase.enabled.is_(True)).count(),
            "unconfirmed": query.filter(TestCase.expected_confirmed.is_(False)).count(),
            "by_type": dict(query.with_entities(TestCase.case_type, func.count()).group_by(TestCase.case_type).all()),
            "by_priority": dict(query.with_entities(TestCase.priority, func.count()).group_by(TestCase.priority).all()),
        }
    )


@router.get("/design-methods")
def design_methods(_: User = Depends(get_current_user)):
    """返回用例生成所依据的业界通用测试设计方法论目录，供前端展示与人工复核说明。"""
    return ok({"methods": case_service.design_method_catalog(),
               "templates": [
                   {"case_type": t[0], "label": t[1], "method": t[2], "priority": t[3]}
                   for t in case_service.CASE_TEMPLATES
               ]})


@router.post("/generate")
def generate_cases(
    endpoint_id: int, client_type: str | None = None,
    db: Session = Depends(get_db), _: User = Depends(require_editor),
):
    """client_type 指定端型（web/android/ios/miniapp/h5/other），为该端注入默认请求头。"""
    created = case_service.generate_from_endpoint(db, endpoint_id, client_type=client_type)
    return ok({"created": len(created), "cases": [CaseOut.model_validate(c).model_dump() for c in created]})


@router.post("")
def create_case(
    payload: CaseIn, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    data = payload.model_dump(exclude_none=True)
    if not data.get("case_no"):
        from uuid import uuid4

        data["case_no"] = f"TC-M-{uuid4().hex[:8].upper()}"
    if repo.count(db, project_id=data.get("project_id"), case_no=data["case_no"]):
        from app.core.errors import ConflictError

        raise ConflictError("用例编号在同一项目下已存在")
    data["source"] = "manual"
    obj = repo.create(db, data)
    return ok(CaseOut.model_validate(obj).model_dump())


@router.get("/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return ok(CaseOut.model_validate(repo.get(db, case_id)).model_dump())


@router.put("/{case_id}")
def update_case(
    case_id: int, payload: CaseUpdate, db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    data = payload.model_dump(exclude_unset=True)
    obj = repo.update(db, repo.get(db, case_id), data)
    return ok(CaseOut.model_validate(obj).model_dump())


@router.delete("/{case_id}")
def delete_case(case_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    repo.delete(db, repo.get(db, case_id))
    return ok(message="用例已删除")


@router.post("/{case_id}/toggle")
def toggle_case(case_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    obj = repo.get(db, case_id)
    obj.enabled = not obj.enabled
    db.add(obj)
    db.commit()
    return ok({"id": obj.id, "enabled": obj.enabled})


@router.post("/{case_id}/confirm-expectation")
def confirm_expectation(
    case_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    obj = repo.get(db, case_id)
    obj.expected_confirmed = True
    db.add(obj)
    db.commit()
    return ok({"id": obj.id, "expected_confirmed": True})
