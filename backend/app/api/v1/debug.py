"""接口调试：基于"已录制的接口资产"选择请求模板并发送，目标地址强制 SSRF 校验。"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.core.errors import NotFoundError, ValidationAppError
from app.core.safe import like_contains
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor
from app.db.base import get_db
from app.db.models import ApiEndpoint, AuditLog, HttpFlow, TestCase, User
from app.services import audit_service, client_profiles as client_profile_service, debug_service, pipeline_service

router = APIRouter(prefix="/debug", tags=["接口调试"])
_PASSWORD_RE = re.compile(r'(?i)("password"\s*:\s*")[^"]*(")')


class DebugIn(BaseModel):
    method: str = Field("GET", min_length=1, max_length=16)
    url: str = Field(..., min_length=1, max_length=2048)
    headers: dict[str, Any] = Field(default_factory=dict)
    query: dict[str, Any] = Field(default_factory=dict)
    body_type: str = Field("none", pattern="^(none|json|form|multipart|raw)$")
    body: Any = None
    timeout: float = Field(10.0, ge=0.1, le=120)
    verify_ssl: bool = True
    environment_id: int | None = None
    variables: dict[str, str] = Field(default_factory=dict)
    endpoint_id: int | None = None
    flow_id: int | None = None
    record: bool = False  # 同时落库为流量 + 接口资产
    save_as_case: bool = False
    case_name: str = ""
    client_type: str | None = None  # web/android/ios/miniapp/h5/other：模拟该端默认请求头


@router.get("/endpoints")
def recorded_endpoints(
    keyword: str | None = None, project_id: int | None = None, limit: int = 200,
    db: Session = Depends(get_db), _: User = Depends(get_current_user),
):
    """调试页左侧列表：只列已录制的接口资产，附最近一次真实流量摘要。"""
    query = db.query(ApiEndpoint).filter(ApiEndpoint.is_deleted.is_(False))
    if project_id:
        query = query.filter(ApiEndpoint.project_id == project_id)
    if keyword:
        like = like_contains(keyword)
        query = query.filter(
            ApiEndpoint.name.like(like, escape="\\")
            | ApiEndpoint.path_template.like(like, escape="\\")
            | ApiEndpoint.host.like(like, escape="\\")
        )
    endpoints = query.order_by(ApiEndpoint.last_seen_at.desc(), ApiEndpoint.id.desc()).limit(min(limit, 500)).all()
    items: list[dict[str, Any]] = []
    for ep in endpoints:
        flow = (
            db.query(HttpFlow)
            .filter(HttpFlow.endpoint_id == ep.id, HttpFlow.is_deleted.is_(False))
            .order_by(HttpFlow.created_at.desc())
            .first()
        )
        case_count = (
            db.query(TestCase)
            .filter(TestCase.endpoint_id == ep.id, TestCase.is_deleted.is_(False))
            .count()
        )
        items.append({
            "id": ep.id, "name": ep.name, "method": ep.method, "host": ep.host,
            "path_template": ep.path_template, "category": ep.category,
            "project_id": ep.project_id, "hit_count": ep.hit_count,
            "case_count": case_count, "last_seen_at": ep.last_seen_at,
            "latest_flow_id": flow.id if flow else None,
            "latest_status": flow.response_status if flow else None,
            "latest_duration_ms": flow.duration_ms if flow else None,
        })
    return ok(items)


@router.get("/endpoints/{endpoint_id}/template")
def endpoint_template(
    endpoint_id: int, flow_id: int | None = None,
    db: Session = Depends(get_db), _: User = Depends(get_current_user),
):
    """从已录制流量还原一个可编辑的调试请求（敏感头/体已脱敏）。"""
    ep = db.get(ApiEndpoint, endpoint_id)
    if ep is None or ep.is_deleted:
        raise NotFoundError("接口资产不存在")
    query = db.query(HttpFlow).filter(HttpFlow.endpoint_id == endpoint_id, HttpFlow.is_deleted.is_(False))
    if flow_id:
        query = query.filter(HttpFlow.id == flow_id)
    flow = query.order_by(HttpFlow.created_at.desc()).first()

    headers: list[dict[str, Any]] = []
    for key, value in (flow.request_headers if flow else {}).items():
        sensitive = str(key).lower() in ("authorization", "cookie", "token")
        headers.append({
            "key": str(key),
            "value": "{{token}}" if str(key).lower() == "authorization" else ("***REDACTED***" if sensitive else str(value)),
            "enabled": not sensitive,
        })
    if not headers:
        headers = [{"key": "Content-Type", "value": "application/json", "enabled": True}]

    params: list[dict[str, Any]] = []
    if flow and flow.query:
        from app.utils.parser import query_params_of

        for key, value in query_params_of(f"http://x/?{flow.query}").items():
            if key and key not in ("{}", "null"):
                params.append({"key": key, "value": value, "enabled": True})
    if not params:
        params = [{"key": "", "value": "", "enabled": True}]

    body_text = flow.request_body if flow else ""
    # 脱敏后的敏感字段还原为变量占位，便于调试页用运行变量直接重放
    if body_text:
        body_text = _PASSWORD_RE.sub(r"\1{{BZ_PASSWORD}}\2", body_text)
    body_type = "none"
    if body_text:
        try:
            json.loads(body_text)
            body_type = "json"
        except (ValueError, TypeError):
            body_type = "raw"
    scheme = "http" if flow and flow.protocol in ("http", "ws") else "https"
    url = flow.url if flow else f"{scheme}://{ep.host}{ep.path_template}"
    return ok({
        "endpoint_id": ep.id, "flow_id": flow.id if flow else None,
        "method": ep.method, "url": url, "headers": headers, "query": params,
        "body_type": body_type, "body": body_text or "{\n  \n}",
        "latest_status": flow.response_status if flow else None,
        "response_excerpt": (flow.response_body or "")[:4000] if flow else "",
        "hint": "敏感值已转为变量：请求体 password 用 {{BZ_PASSWORD}}，Authorization 用 {{token}}，在「运行变量」中填入真实值即可重放。",
    })


@router.post("/send")
def send_request(
    payload: DebugIn, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    # 按端型注入默认请求头（显式填写的头优先），使调试与保存的用例带上端标识
    effective_headers = client_profile_service.merge_headers(payload.headers, payload.client_type)
    if payload.record:
        # 有接口资产时归属其项目，避免另建链路项目
        ep = db.get(ApiEndpoint, payload.endpoint_id) if payload.endpoint_id else None
        project = pipeline_service.chain_project(db, ep.project_id if ep and ep.project_id else None)
        session = pipeline_service.chain_session(db, project)
        env = pipeline_service.chain_environment(db, project)
        result = pipeline_service.probe(
            db, method=payload.method, url=payload.url, headers=effective_headers,
            query=payload.query, body_type=payload.body_type, body=payload.body,
            capture_id=session.capture_id, record=True, variables=payload.variables,
            timeout=payload.timeout, environment_id=env.id,
        )
    else:
        result = debug_service.send(
            db,
            method=payload.method,
            url=payload.url,
            headers=effective_headers,
            query=payload.query,
            body_type=payload.body_type,
            body=payload.body,
            timeout=payload.timeout,
            verify_ssl=payload.verify_ssl,
            environment_id=payload.environment_id,
            extra_variables=payload.variables,
        )

    saved_case: dict[str, Any] | None = None
    if payload.save_as_case:
        parsed = urlsplit(payload.url)
        config = {
            "method": payload.method.upper(), "scheme": parsed.scheme or "https",
            "host": parsed.netloc, "path": parsed.path or "/",
            "headers": effective_headers, "query": payload.query,
            "body_type": payload.body_type, "body": payload.body,
        }
        case = TestCase(
            case_no=f"TC-D-{uuid4().hex[:8].upper()}",
            project_id=pipeline_service.chain_project(db, None).id if not payload.endpoint_id else (
                db.get(ApiEndpoint, payload.endpoint_id).project_id if db.get(ApiEndpoint, payload.endpoint_id) else None
            ),
            endpoint_id=payload.endpoint_id,
            name=payload.case_name or f"调试保存·{payload.method.upper()} {parsed.path or '/'}",
            method=payload.method.upper(), path=parsed.path or "/",
            request_config=config,
            expected_status=200,
            expected_response="由调试请求保存，预期结果待人工确认",
            assertions=[{"type": "status_code", "op": "eq", "expected": 200}],
            expected_confirmed=False, enabled=True, source="manual",
            notes=f"由接口调试页保存（端型={client_profile_service.normalize(payload.client_type) or '未指定'}）；断言需按业务语义复核",
        )
        db.add(case)
        db.commit()
        saved_case = {"id": case.id, "case_no": case.case_no, "name": case.name}

    # 审计只记录元信息，绝不记录明文 Token/Cookie/Body
    audit_service.record(
        db, "debug.send", actor=user.username, resource_type="http_debug",
        resource_id=result.get("host", ""),
        detail={
            "method": payload.method, "host": result.get("host"),
            "status_code": result.get("status_code"),
            "duration_ms": result.get("duration_ms"),
            "endpoint_id": payload.endpoint_id or result.get("endpoint_id"),
            "flow_id": payload.flow_id, "recorded": bool(payload.record),
            "client_type": client_profile_service.normalize(payload.client_type) or "",
        },
        ip=request.client.host if request.client else "",
    )
    if saved_case:
        result["saved_case"] = saved_case
    return ok(result)


@router.get("/history")
def debug_history(
    paging: dict = Depends(pagination), db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(AuditLog).filter(AuditLog.action == "debug.send")
    total = query.count()
    rows = (
        query.order_by(AuditLog.created_at.desc())
        .offset((paging["page"] - 1) * paging["page_size"])
        .limit(paging["page_size"])
        .all()
    )
    return page(
        [
            {
                "id": r.id, "actor": r.actor, "host": r.resource_id,
                "detail": r.detail, "created_at": r.created_at,
            }
            for r in rows
        ],
        total, paging["page"], paging["page_size"],
    )
