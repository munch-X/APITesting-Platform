"""流量管理：原始流量查询、详情、删除、重解析。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.errors import NotFoundError
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db, utcnow
from app.db.models import ApiSchema, HttpFlow, User
from app.repositories.base import CRUDBase
from app.utils.parser import content_type_of, extract_structure, parse_body

router = APIRouter(prefix="/flows", tags=["流量管理"])
repo = CRUDBase[HttpFlow, "HttpFlowIn", "HttpFlowUpdate"](HttpFlow)


def _brief(flow: HttpFlow) -> dict[str, Any]:
    return {
        "id": flow.id,
        "flow_id": flow.flow_id,
        "capture_id": flow.capture_id,
        "session_id": flow.session_id,
        "project_id": flow.project_id,
        "application_id": flow.application_id,
        "endpoint_id": flow.endpoint_id,
        "method": flow.method,
        "url": flow.url,
        "host": flow.host,
        "path": flow.path,
        "response_status": flow.response_status,
        "duration_ms": flow.duration_ms,
        "content_type": flow.content_type,
        "is_binary": flow.is_binary,
        "body_truncated": flow.body_truncated,
        "error_message": flow.error_message,
        "started_at": flow.started_at,
        "created_at": flow.created_at,
    }


@router.get("")
def list_flows(
    paging: dict = Depends(pagination),
    project_id: int | None = None,
    session_id: int | None = None,
    endpoint_id: int | None = None,
    method: str | None = None,
    response_status: int | None = None,
    host: str | None = None,
    protocol: str | None = None,
    keyword: str | None = None,
    days: int | None = Query(None, ge=1, le=365, description="仅查最近 N 天"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    predicates = []
    if days:
        predicates.append(HttpFlow.created_at >= utcnow() - timedelta(days=days))
    items, total = repo.list(
        db,
        page=paging["page"],
        page_size=paging["page_size"],
        filters={
            "project_id": project_id, "session_id": session_id, "endpoint_id": endpoint_id,
            "method": method, "response_status": response_status, "host": host,
            "protocol": protocol,
        },
        keyword=keyword, keyword_fields=("url", "path", "host", "flow_id"),
        sort_by=paging["sort_by"], order=paging["order"],
        extra_predicates=predicates,
    )
    return page([_brief(i) for i in items], total, paging["page"], paging["page_size"])


@router.get("/stats")
def flow_stats(
    project_id: int | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    from sqlalchemy import func

    query = db.query(HttpFlow).filter(HttpFlow.is_deleted.is_(False))
    if project_id:
        query = query.filter(HttpFlow.project_id == project_id)
    total = query.count()
    errors = query.filter(HttpFlow.response_status >= 400).count()
    avg = query.with_entities(func.avg(HttpFlow.duration_ms)).scalar() or 0
    methods = dict(
        db.query(HttpFlow.method, func.count())
        .filter(HttpFlow.is_deleted.is_(False))
        .group_by(HttpFlow.method)
        .all()
    )
    return ok({"total": total, "errors": errors, "avg_duration_ms": round(float(avg), 2), "methods": methods})


@router.get("/{flow_id}")
def get_flow(
    flow_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    flow = repo.get(db, flow_id)
    data = _brief(flow)
    data.update(
        {
            "query_string": flow.query,
            "http_version": flow.http_version,
            "protocol": flow.protocol,
            "request_headers": flow.request_headers,
            "request_body": flow.request_body,
            "request_body_encoding": flow.request_body_encoding,
            "response_headers": flow.response_headers,
            "response_body": flow.response_body,
            "response_body_encoding": flow.response_body_encoding,
            "request_size": flow.request_size,
            "response_size": flow.response_size,
            "finished_at": flow.finished_at,
            "redacted_fields": flow.redacted_fields,
            "schemas": [
                {"id": s.id, "direction": s.direction, "structure": s.structure, "example": s.example}
                for s in db.query(ApiSchema)
                .filter(ApiSchema.endpoint_id == flow.endpoint_id, ApiSchema.source_flow_id == flow.flow_id)
                .all()
            ],
        }
    )
    return ok(data)


@router.delete("/{flow_id}")
def delete_flow(
    flow_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    repo.delete(db, repo.get(db, flow_id))
    return ok(message="流量已删除")


@router.post("/{flow_id}/reparse")
def reparse_flow(
    flow_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    """按当前解析规则重建结构快照（不修改原始流量）。"""
    flow = repo.get(db, flow_id)
    created = 0
    for direction, body, headers in (
        ("request", flow.request_body, flow.request_headers),
        ("response", flow.response_body, flow.response_headers),
    ):
        ct = content_type_of(headers)
        structure = extract_structure(parse_body(body, ct)) if body else {}
        existing = (
            db.query(ApiSchema)
            .filter(
                ApiSchema.endpoint_id == flow.endpoint_id,
                ApiSchema.direction == direction,
                ApiSchema.source_flow_id == flow.flow_id,
            )
            .first()
        )
        if existing is None and flow.endpoint_id and structure:
            db.add(
                ApiSchema(
                    endpoint_id=flow.endpoint_id,
                    direction=direction,
                    content_type=ct,
                    structure=structure,
                    example=body[:2000],
                    source_flow_id=flow.flow_id,
                )
            )
            created += 1
        elif existing is not None:
            existing.structure = structure
            existing.updated_at = utcnow()
            db.add(existing)
    db.commit()
    return ok({"schemas_created": created})
