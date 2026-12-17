"""测试执行：发起执行、查询执行记录与明细日志。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.errors import NotFoundError
from app.core.response import ok, page
from app.core.security import get_current_user
from app.db.base import get_db
from app.db.models import ExecutionLog, ExecutionResult, TestExecution, User
from app.executor.runner import execute
from app.repositories.base import CRUDBase

router = APIRouter(prefix="/executions", tags=["测试执行"])
repo = CRUDBase[TestExecution, "RunIn", "RunIn"](TestExecution)


class RunIn(BaseModel):
    project_id: int | None = None
    environment_id: int | None = None
    case_ids: list[int] | None = None
    suite_id: int | None = None
    scenario_id: int | None = None
    trigger: str = "manual"


def _execution(e: TestExecution) -> dict[str, Any]:
    return {
        "id": e.id, "execution_no": e.execution_no, "project_id": e.project_id,
        "environment_id": e.environment_id, "suite_id": e.suite_id,
        "trigger": e.trigger, "status": e.status, "total": e.total,
        "passed": e.passed, "failed": e.failed, "skipped": e.skipped,
        "errored": e.errored, "pass_rate": e.pass_rate,
        "avg_duration_ms": e.avg_duration_ms, "p95_duration_ms": e.p95_duration_ms,
        "started_at": e.started_at, "finished_at": e.finished_at,
        "error_message": e.error_message, "created_at": e.created_at,
    }


@router.post("/run")
def run(payload: RunIn, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if not any([payload.case_ids, payload.suite_id, payload.scenario_id]):
        from app.core.errors import ValidationAppError

        raise ValidationAppError("请至少指定用例、测试计划或场景之一")
    execution = execute(
        db,
        project_id=payload.project_id,
        environment_id=payload.environment_id,
        case_ids=payload.case_ids,
        suite_id=payload.suite_id,
        scenario_id=payload.scenario_id,
        trigger=payload.trigger,
    )
    return ok(_execution(execution))


@router.get("")
def list_executions(
    paging: dict = Depends(pagination), project_id: int | None = None,
    status: str | None = None, keyword: str | None = None,
    db: Session = Depends(get_db), _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={"project_id": project_id, "status": status},
        keyword=keyword, keyword_fields=("execution_no", "error_message"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([_execution(i) for i in items], total, paging["page"], paging["page_size"])


@router.get("/{execution_id}")
def get_execution(
    execution_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    execution = repo.find(db, execution_id)
    if execution is None:
        raise NotFoundError("执行记录不存在")
    data = _execution(execution)
    data["results"] = [
        {
            "id": r.id, "case_id": r.case_id, "case_no": r.case_no, "case_name": r.case_name,
            "endpoint_id": r.endpoint_id, "status": r.status, "duration_ms": r.duration_ms,
            "status_code": r.status_code, "request_summary": r.request_summary,
            "response_summary": r.response_summary, "assertion_details": r.assertion_details,
            "error_message": r.error_message, "extracted_vars": r.extracted_vars,
        }
        for r in db.query(ExecutionResult)
        .filter(ExecutionResult.execution_id == execution_id, ExecutionResult.is_deleted.is_(False))
        .order_by(ExecutionResult.id)
        .all()
    ]
    return ok(data)


@router.get("/{execution_id}/logs")
def execution_logs(
    execution_id: int, page_no: int = 1, page_size: int = 100,
    level: str | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(ExecutionLog).filter(ExecutionLog.execution_id == execution_id)
    if level:
        query = query.filter(ExecutionLog.level == level)
    total = query.count()
    rows = (
        query.order_by(ExecutionLog.id)
        .offset((page_no - 1) * page_size)
        .limit(min(page_size, 500))
        .all()
    )
    return page(
        [
            {
                "id": r.id, "level": r.level, "message": r.message,
                "context": r.context, "created_at": r.created_at,
            }
            for r in rows
        ],
        total, page_no, page_size,
    )


@router.delete("/{execution_id}")
def delete_execution(
    execution_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    repo.delete(db, repo.get(db, execution_id))
    return ok(message="执行记录已删除")
