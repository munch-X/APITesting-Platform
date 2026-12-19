"""AI 辅助测试：所有产出均为建议，正式资产必须经人工审核后写入。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.provider import get_provider
from app.core.response import ok
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import ApiEndpoint, ExecutionResult, TestCase, TestExecution, User
from app.services import case_service

router = APIRouter(prefix="/ai", tags=["AI测试助手"])
provider = get_provider()


class ReviewEndpointIn(BaseModel):
    category: str | None = None
    reviewed: bool = True
    parameter_usages: list[dict[str, str]] = Field(default_factory=list)


class ApplyCasesIn(BaseModel):
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    reviewed_names: list[str] = Field(default_factory=list)
    confirm_expectations: bool = False


@router.get("/status")
def ai_status(_: User = Depends(get_current_user)):
    return ok(
        {
            "enabled": provider.name != "local-heuristic",
            "provider": provider.name,
            "note": "AI 产出均为建议，需人工审核后方可写入正式用例/断言",
        }
    )


def _context(db: Session, endpoint: ApiEndpoint) -> dict[str, Any]:
    related = (
        db.query(ApiEndpoint)
        .filter(
            ApiEndpoint.host == endpoint.host,
            ApiEndpoint.id != endpoint.id,
            ApiEndpoint.is_deleted.is_(False),
        )
        .order_by(ApiEndpoint.hit_count.desc())
        .limit(8)
        .all()
    )
    return {
        "endpoint_id": endpoint.id,
        "method": endpoint.method,
        "host": endpoint.host,
        "path_template": endpoint.path_template,
        "category": endpoint.category,
        "parameters": [
            {
                "name": p.name, "location": p.location, "data_type": p.data_type,
                "sample_value": p.sample_value,
                "required_confirmed": p.required_confirmed,
                "ai_usage": p.ai_usage,
            }
            for p in endpoint.parameters if not p.is_deleted
        ],
        "related_endpoints": [
            {"id": r.id, "method": r.method, "path_template": r.path_template} for r in related
        ],
        "base_request": case_service.build_request_config(endpoint),
    }


@router.post("/analyze-endpoint/{endpoint_id}")
def analyze_endpoint(
    endpoint_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    endpoint = case_service.get_endpoint(db, endpoint_id)
    return ok(provider.analyze(_context(db, endpoint)))


@router.post("/review-endpoint/{endpoint_id}")
def review_endpoint(
    endpoint_id: int, payload: ReviewEndpointIn, db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    endpoint = case_service.get_endpoint(db, endpoint_id)
    if payload.category:
        endpoint.ai_category = payload.category
        endpoint.category = payload.category
    endpoint.ai_reviewed = payload.reviewed
    for usage in payload.parameter_usages:
        name = usage.get("name")
        param = next((p for p in endpoint.parameters if p.name == name), None)
        if param:
            param.ai_usage = usage.get("usage", "")
            param.ai_reviewed = payload.reviewed
            db.add(param)
    db.add(endpoint)
    db.commit()
    db.refresh(endpoint)
    return ok({"id": endpoint.id, "category": endpoint.category, "ai_reviewed": endpoint.ai_reviewed})


@router.post("/case-candidates/{endpoint_id}")
def case_candidates(
    endpoint_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    endpoint = case_service.get_endpoint(db, endpoint_id)
    suggestions = provider.suggest_cases(_context(db, endpoint))
    return ok({"endpoint_id": endpoint_id, "candidates": suggestions, "requires_review": True})


@router.post("/apply-cases/{endpoint_id}")
def apply_cases(
    endpoint_id: int, payload: ApplyCasesIn, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    """仅写入人工勾选的候选；未确认的预期保持 expected_confirmed=False。"""
    endpoint = case_service.get_endpoint(db, endpoint_id)
    applied: list[dict[str, Any]] = []
    for candidate in payload.candidates:
        name = str(candidate.get("name") or "")
        if name not in payload.reviewed_names:
            continue
        from uuid import uuid4

        case = TestCase(
            case_no=f"TC-AI-{uuid4().hex[:8].upper()}",
            project_id=endpoint.project_id,
            endpoint_id=endpoint.id,
            name=name,
            precondition="AI 生成候选，已经人工审核",
            method=str(candidate.get("request_config", {}).get("method") or endpoint.method),
            path=str(candidate.get("request_config", {}).get("path") or endpoint.path_template),
            request_config=candidate.get("request_config") or {},
            expected_response=str(candidate.get("expected_response") or "待业务确认"),
            assertions=candidate.get("assertions") or [],
            priority=str(candidate.get("priority") or "P2"),
            case_type=str(candidate.get("case_type") or "ai_generated"),
            expected_confirmed=bool(payload.confirm_expectations and candidate.get("expected_confirmed")),
            enabled=True,
            source="ai",
            ai_reviewed=True,
            notes=(
                f"[{candidate.get('design_method') or 'AI 建议'}] "
                f"由 {provider.name} 生成，审核人={user.username}"
            ),
        )
        db.add(case)
        applied.append({"name": name, "case_no": case.case_no})
    db.commit()
    return ok({"applied": len(applied), "cases": applied})


@router.post("/execution-summary/{execution_id}")
def execution_summary(
    execution_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    execution = db.get(TestExecution, execution_id)
    if execution is None or execution.is_deleted:
        from app.core.errors import NotFoundError

        raise NotFoundError("执行记录不存在")
    failed = (
        db.query(ExecutionResult)
        .filter(
            ExecutionResult.execution_id == execution_id,
            ExecutionResult.status == "failed",
            ExecutionResult.is_deleted.is_(False),
        )
        .all()
    )
    failed_endpoints = sorted({str(r.endpoint_id) for r in failed if r.endpoint_id})
    return ok(
        {
            "summary": provider.summarize(
                {
                    "total": execution.total,
                    "passed": execution.passed,
                    "failed": execution.failed,
                    "pass_rate": execution.pass_rate,
                    "failed_endpoints": failed_endpoints,
                }
            ),
            "requires_review": True,
        }
    )


@router.post("/scenario-suggestion/{project_id}")
def scenario_suggestion(
    project_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    """按路径前缀和调用热度推测业务链路，输出为建议，不直接落库。"""
    endpoints = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.project_id == project_id, ApiEndpoint.is_deleted.is_(False))
        .order_by(ApiEndpoint.hit_count.desc())
        .limit(30)
        .all()
    )
    groups: dict[str, list[dict[str, Any]]] = {}
    for ep in endpoints:
        prefix = "/".join(ep.path_template.split("/")[:3]) or "/"
        groups.setdefault(prefix, []).append(
            {"id": ep.id, "method": ep.method, "path": ep.path_template, "hits": ep.hit_count}
        )
    chains = [
        {"name": f"候选链路：{prefix}", "steps": steps, "requires_review": True}
        for prefix, steps in groups.items() if len(steps) >= 2
    ]
    return ok({"chains": chains, "note": "链路基于调用热度与路径前缀推测，需人工确认业务顺序"})
