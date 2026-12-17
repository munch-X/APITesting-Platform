"""业务场景编排：场景与步骤（支持参数提取与关联）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import BusinessScenario, ScenarioStep, User
from app.repositories.base import CRUDBase

router = APIRouter(prefix="/scenarios", tags=["业务场景"])
repo = CRUDBase[BusinessScenario, "ScenarioIn", "ScenarioUpdate"](BusinessScenario)
step_repo = CRUDBase[ScenarioStep, "StepIn", "StepUpdate"](ScenarioStep)


class ScenarioIn(BaseModel):
    project_id: int | None = None
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    status: str = "draft"


class ScenarioUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    status: str | None = None


class StepIn(BaseModel):
    endpoint_id: int | None = None
    order_no: int = Field(1, ge=1)
    name: str = ""
    request_config: dict[str, Any] = Field(default_factory=dict)
    extract_config: dict[str, Any] = Field(default_factory=dict)
    assert_config: list[dict[str, Any]] = Field(default_factory=list)


class StepUpdate(BaseModel):
    endpoint_id: int | None = None
    order_no: int | None = None
    name: str | None = None
    request_config: dict[str, Any] | None = None
    extract_config: dict[str, Any] | None = None
    assert_config: list[dict[str, Any]] | None = None


def _scenario(s: BusinessScenario) -> dict[str, Any]:
    return {
        "id": s.id, "project_id": s.project_id, "name": s.name,
        "description": s.description, "status": s.status,
        "ai_generated": s.ai_generated, "ai_reviewed": s.ai_reviewed,
        "step_count": len([x for x in s.steps if not x.is_deleted]),
        "created_at": s.created_at,
    }


def _step(s: ScenarioStep) -> dict[str, Any]:
    return {
        "id": s.id, "scenario_id": s.scenario_id, "endpoint_id": s.endpoint_id,
        "order_no": s.order_no, "name": s.name,
        "request_config": s.request_config, "extract_config": s.extract_config,
        "assert_config": s.assert_config,
    }


@router.get("")
def list_scenarios(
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
    return page([_scenario(i) for i in items], total, paging["page"], paging["page_size"])


@router.post("")
def create_scenario(payload: ScenarioIn, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    return ok(_scenario(repo.create(db, payload)))


@router.get("/{scenario_id}")
def get_scenario(scenario_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    obj = repo.get(db, scenario_id)
    data = _scenario(obj)
    data["steps"] = [_step(s) for s in obj.steps if not s.is_deleted]
    return ok(data)


@router.put("/{scenario_id}")
def update_scenario(scenario_id: int, payload: ScenarioUpdate, db: Session = Depends(get_db),
                    _: User = Depends(require_editor)):
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    return ok(_scenario(repo.update(db, repo.get(db, scenario_id), data)))


@router.delete("/{scenario_id}")
def delete_scenario(scenario_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)):
    repo.delete(db, repo.get(db, scenario_id))
    return ok(message="场景已删除")


@router.post("/{scenario_id}/steps")
def create_step(scenario_id: int, payload: StepIn, db: Session = Depends(get_db),
                _: User = Depends(require_editor)):
    repo.get(db, scenario_id)
    return ok(_step(step_repo.create(db, {**payload.model_dump(), "scenario_id": scenario_id})))


@router.put("/{scenario_id}/steps/{step_id}")
def update_step(scenario_id: int, step_id: int, payload: StepUpdate,
                db: Session = Depends(get_db), _: User = Depends(require_editor)):
    step = step_repo.find(db, step_id)
    if step is None or step.scenario_id != scenario_id:
        from app.core.errors import NotFoundError

        raise NotFoundError("步骤不存在")
    data = payload.model_dump(exclude_unset=True)
    return ok(_step(step_repo.update(db, step, data)))


@router.delete("/{scenario_id}/steps/{step_id}")
def delete_step(scenario_id: int, step_id: int, db: Session = Depends(get_db),
                _: User = Depends(require_editor)):
    step = step_repo.find(db, step_id)
    if step is None or step.scenario_id != scenario_id:
        from app.core.errors import NotFoundError

        raise NotFoundError("步骤不存在")
    step_repo.delete(db, step)
    return ok(message="步骤已删除")
