"""一键链路测试：从登录接口出发跑通录制、资产、用例、场景、执行、报告。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.response import ok
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import User
from app.services import audit_service, pipeline_service

router = APIRouter(prefix="/pipelines", tags=["链路测试"])


class RunIn(BaseModel):
    project_id: int | None = None
    user: str | None = None
    password: str | None = None
    mode: str = Field("full", pattern="^(record|full)$")


class RecordIn(BaseModel):
    project_id: int | None = None
    method: str = Field("GET", min_length=1, max_length=16)
    url: str = Field(..., min_length=1, max_length=2048)
    headers: dict[str, Any] = Field(default_factory=dict)
    query: dict[str, Any] = Field(default_factory=dict)
    body_type: str = Field("none", pattern="^(none|json|form|multipart|raw)$")
    body: Any = None
    variables: dict[str, str] = Field(default_factory=dict)
    timeout: float = Field(15.0, ge=0.1, le=120)


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """链路现状，用于页面展示已录制接口/用例/最近执行。"""
    return ok(pipeline_service.overview(db))


@router.post("/run")
def run(payload: RunIn, request: Request, db: Session = Depends(get_db),
        user: User = Depends(require_editor)):
    """一键完整链路（mode=record 时只录制登录与业务接口）。"""
    result = pipeline_service.run_chain(
        db, project_id=payload.project_id, user=payload.user,
        password=payload.password, mode=payload.mode,
    )
    audit_service.record(
        db, "pipeline.run", actor=user.username, resource_type="pipeline",
        resource_id=str(result["project"]["id"]),
        detail={"mode": payload.mode, "summary": result.get("summary")},
        ip=request.client.host if request.client else "",
    )
    return ok(result)


@router.post("/record")
def record(payload: RecordIn, request: Request, db: Session = Depends(get_db),
           user: User = Depends(require_editor)):
    """主动请求任意接口并录制成流量 + 接口资产（调试页「录制到资产」用）。"""
    result = pipeline_service.record_request(
        db, project_id=payload.project_id, method=payload.method, url=payload.url,
        headers=payload.headers, query=payload.query, body_type=payload.body_type,
        body=payload.body, variables=payload.variables, timeout=payload.timeout,
    )
    audit_service.record(
        db, "pipeline.record", actor=user.username, resource_type="api_endpoint",
        resource_id=str(result.get("endpoint_id") or ""),
        detail={"method": payload.method, "status_code": result.get("status_code")},
        ip=request.client.host if request.client else "",
    )
    return ok(result)
