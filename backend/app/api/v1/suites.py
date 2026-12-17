"""测试计划 / 套件管理。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import TestSuite, User
from app.repositories.base import CRUDBase

router = APIRouter(prefix="/suites", tags=["测试计划"])
repo = CRUDBase[TestSuite, "SuiteIn", "SuiteUpdate"](TestSuite)


class SuiteIn(BaseModel):
    project_id: int | None = None
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    environment_id: int | None = None
    case_ids: list[int] = Field(default_factory=list)
    scenario_ids: list[int] = Field(default_factory=list)
    enabled: bool = True


class SuiteUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    environment_id: int | None = None
    case_ids: list[int] | None = None
    scenario_ids: list[int] | None = None
    enabled: bool | None = None


def _suite(s: TestSuite) -> dict[str, Any]:
    return {
        "id": s.id, "project_id": s.project_id, "name": s.name,
        "description": s.description, "environment_id": s.environment_id,
        "case_ids": s.case_ids, "scenario_ids": s.scenario_ids,
        "case_count": len(s.case_ids or []), "enabled": s.enabled,
        "created_at": s.created_at,
    }


@router.get("")
def list_suites(
    paging: dict = Depends(pagination), project_id: int | None = None,
    keyword: str | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={"project_id": project_id}, keyword=keyword,
        keyword_fields=("name", "description"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([_suite(i) for i in items], total, paging["page"], paging["page_size"])


@router.post("")
def create_suite(payload: SuiteIn, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    return ok(_suite(repo.create(db, payload)))


@router.get("/{suite_id}")
def get_suite(suite_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return ok(_suite(repo.get(db, suite_id)))


@router.put("/{suite_id}")
def update_suite(suite_id: int, payload: SuiteUpdate, db: Session = Depends(get_db),
                 _: User = Depends(require_editor)):
    data = payload.model_dump(exclude_unset=True)
    return ok(_suite(repo.update(db, repo.get(db, suite_id), data)))


@router.delete("/{suite_id}")
def delete_suite(suite_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    repo.delete(db, repo.get(db, suite_id))
    return ok(message="测试计划已删除")
