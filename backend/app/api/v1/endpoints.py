"""接口资产：搜索、详情、人工审核、参数确认、导入导出。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import ApiEndpoint, ApiSchema, HttpFlow, User
from app.repositories.base import CRUDBase
from app.services import endpoint_service
from app.utils.parser import normalize_path

router = APIRouter(prefix="/endpoints", tags=["接口资产"])
repo = CRUDBase[ApiEndpoint, "EndpointIn", "EndpointUpdate"](ApiEndpoint)


class EndpointUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    owner: str | None = None
    importance: str | None = Field(None, pattern="^(high|normal|low)$")
    version: str | None = None
    status: str | None = None
    notes: str | None = None


class PathReviewIn(BaseModel):
    path_template: str = Field(..., min_length=1, max_length=512)


class ParamConfirmIn(BaseModel):
    required: bool | None = None
    data_type: str | None = None
    description: str | None = None


def _brief(ep: ApiEndpoint) -> dict[str, Any]:
    return {
        "id": ep.id,
        "fingerprint": ep.fingerprint,
        "project_id": ep.project_id,
        "name": ep.name,
        "method": ep.method,
        "host": ep.host,
        "path_template": ep.path_template,
        "category": ep.category,
        "tags": ep.tags,
        "owner": ep.owner,
        "importance": ep.importance,
        "version": ep.version,
        "status": ep.status,
        "hit_count": ep.hit_count,
        "last_seen_at": ep.last_seen_at,
        "ai_category": ep.ai_category,
        "ai_reviewed": ep.ai_reviewed,
        "notes": ep.notes,
        "created_at": ep.created_at,
    }


@router.get("")
def list_endpoints(
    paging: dict = Depends(pagination),
    project_id: int | None = None,
    method: str | None = None,
    host: str | None = None,
    category: str | None = None,
    importance: str | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={
            "project_id": project_id, "method": method, "host": host,
            "category": category, "importance": importance,
        },
        keyword=keyword, keyword_fields=("name", "host", "path_template", "fingerprint", "notes"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([_brief(i) for i in items], total, paging["page"], paging["page_size"])


@router.get("/export")
def export_endpoints(
    ids: list[int] | None = Query(None), db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return ok(endpoint_service.export_endpoints(db, ids))


@router.post("/import")
def import_endpoints(
    items: list[dict[str, Any]] = Body(..., embed=True), db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    return ok(endpoint_service.import_endpoints(db, items))


@router.get("/stats")
def endpoint_stats(
    project_id: int | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    from sqlalchemy import func

    query = db.query(ApiEndpoint).filter(ApiEndpoint.is_deleted.is_(False))
    if project_id:
        query = query.filter(ApiEndpoint.project_id == project_id)
    total = query.count()
    by_method = dict(query.with_entities(ApiEndpoint.method, func.count()).group_by(ApiEndpoint.method).all())
    by_category = dict(query.with_entities(ApiEndpoint.category, func.count()).group_by(ApiEndpoint.category).all())
    pending_review = query.filter(ApiEndpoint.ai_reviewed.is_(False), ApiEndpoint.ai_category != "").count()
    return ok({"total": total, "by_method": by_method, "by_category": by_category, "pending_ai_review": pending_review})


@router.get("/{endpoint_id}")
def get_endpoint(
    endpoint_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    ep = endpoint_service.get_endpoint(db, endpoint_id)
    data = _brief(ep)
    data["parameters"] = [
        {
            "id": p.id, "name": p.name, "location": p.location, "data_type": p.data_type,
            "sample_value": p.sample_value, "required_inferred": p.required_inferred,
            "required_confirmed": p.required_confirmed, "is_sensitive": p.is_sensitive,
            "description": p.description, "ai_usage": p.ai_usage, "ai_reviewed": p.ai_reviewed,
        }
        for p in ep.parameters if not p.is_deleted
    ]
    data["schemas"] = [
        {
            "id": s.id, "direction": s.direction, "content_type": s.content_type,
            "structure": s.structure, "example": s.example, "source_flow_id": s.source_flow_id,
        }
        for s in db.query(ApiSchema)
        .filter(ApiSchema.endpoint_id == endpoint_id, ApiSchema.is_deleted.is_(False))
        .order_by(ApiSchema.created_at.desc())
        .limit(20)
        .all()
    ]
    data["recent_flows"] = [
        {
            "id": f.id, "method": f.method, "url": f.url,
            "response_status": f.response_status, "duration_ms": f.duration_ms,
            "started_at": f.started_at,
        }
        for f in db.query(HttpFlow)
        .filter(HttpFlow.endpoint_id == endpoint_id, HttpFlow.is_deleted.is_(False))
        .order_by(HttpFlow.created_at.desc())
        .limit(20)
        .all()
    ]
    data["path_suggestion"] = normalize_path(ep.path_template)[0]
    return ok(data)


@router.put("/{endpoint_id}")
def update_endpoint(
    endpoint_id: int, payload: EndpointUpdate, db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    return ok(_brief(endpoint_service.update_metadata(db, endpoint_id, data)))


@router.post("/{endpoint_id}/review-path")
def review_path(
    endpoint_id: int, payload: PathReviewIn, db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    return ok(_brief(endpoint_service.review_path_template(db, endpoint_id, payload.path_template)))


@router.post("/{endpoint_id}/parameters/{param_id}/confirm")
def confirm_param(
    endpoint_id: int, param_id: int, payload: ParamConfirmIn,
    db: Session = Depends(get_db), _: User = Depends(require_editor),
):
    p = endpoint_service.confirm_parameter(
        db, endpoint_id, param_id,
        required=payload.required, data_type=payload.data_type, description=payload.description,
    )
    return ok({"id": p.id, "name": p.name, "required_confirmed": p.required_confirmed, "data_type": p.data_type})


@router.delete("/{endpoint_id}")
def delete_endpoint(
    endpoint_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    endpoint_service.get_endpoint(db, endpoint_id)
    repo.delete(db, repo.get(db, endpoint_id))
    return ok(message="接口资产已删除")
