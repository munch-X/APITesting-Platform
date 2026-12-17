"""流量落库与接口资产归一化服务。

原始流量 / 接口资产 / 参数 / Schema 分表存储，单次上报在一个事务内完成。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings
from app.core.logging import get_logger
from app.db.base import utcnow
from app.db.models import ApiEndpoint, ApiParameter, ApiSchema, CaptureSession, HttpFlow

logger = get_logger(__name__)


def _parse_ts(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except (ValueError, TypeError):
        return None


def _safe_str(value: Any, limit: int | None = None) -> str:
    text = "" if value is None else str(value)
    return text[:limit] if limit else text


def ingest_batch(db: Session, capture_id: str, flows: list[dict[str, Any]]) -> dict[str, int]:
    """幂等批量入库；已存在的 flow_id 直接跳过。"""
    session = (
        db.query(CaptureSession)
        .filter(CaptureSession.capture_id == capture_id, CaptureSession.is_deleted.is_(False))
        .first()
    )
    if session is None:
        session = CaptureSession(
            name=f"自动会话-{capture_id[:8]}",
            capture_id=capture_id,
            status="running",
            started_at=utcnow(),
        )
        db.add(session)
        db.flush()

    inserted = 0
    duplicated = 0
    endpoints_created = 0
    errors = 0

    for item in flows:
        flow_id = _safe_str(item.get("flow_id"))
        if not flow_id:
            errors += 1
            continue
        exists = db.query(HttpFlow.id).filter(HttpFlow.flow_id == flow_id).first()
        if exists:
            duplicated += 1
            continue
        try:
            with db.begin_nested():  # 单条脏数据用保存点隔离，不污染整批
                endpoint = _upsert_endpoint(db, item, session.project_id)
                if endpoint and getattr(endpoint, "_created_now", False):
                    endpoints_created += 1
                db.add(
                    HttpFlow(
                        flow_id=flow_id,
                        client_id=_safe_str(item.get("client_id"), 64),
                        capture_id=capture_id,
                        session_id=session.id,
                        project_id=session.project_id,
                        application_id=session.application_id,
                        endpoint_id=endpoint.id if endpoint else None,
                        method=_safe_str(item.get("method"), 16).upper() or "GET",
                        url=_safe_str(item.get("url")),
                        host=_safe_str(item.get("host"), 255),
                        path=_safe_str(item.get("path")),
                        query=_safe_str(item.get("query_string") or item.get("query"), 4000),
                        http_version=_safe_str(item.get("http_version"), 16),
                        protocol=_safe_str(item.get("protocol"), 16) or "http",
                        content_type=_safe_str(item.get("content_type"), 128),
                        request_headers=item.get("request_headers") or {},
                        request_body=_safe_str(item.get("request_body"), settings.MAX_BODY_SIZE),
                        request_body_encoding=_safe_str(item.get("request_body_encoding"), 32) or "text",
                        response_status=item.get("response_status"),
                        response_headers=item.get("response_headers") or {},
                        response_body=_safe_str(item.get("response_body"), settings.MAX_BODY_SIZE),
                        response_body_encoding=_safe_str(item.get("response_body_encoding"), 32) or "text",
                        request_size=int(item.get("request_size") or 0),
                        response_size=int(item.get("response_size") or 0),
                        duration_ms=int(item.get("duration_ms") or 0),
                        started_at=_parse_ts(item.get("started_at")) or utcnow(),
                        finished_at=_parse_ts(item.get("finished_at")),
                        error_message=_safe_str(item.get("error_message")),
                        is_binary=bool(item.get("is_binary")),
                        body_truncated=bool(item.get("body_truncated")),
                        redacted_fields=item.get("redacted_fields") or [],
                    )
                )
            inserted += 1
        except Exception as exc:  # 单条脏数据不能阻塞整批
            errors += 1
            logger.warning("流量入库失败 flow_id=%s: %s", flow_id, exc)

    session.flow_count = int(session.flow_count or 0) + inserted
    session.updated_at = utcnow()
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("批次提交失败: %s", exc)
        raise
    return {
        "inserted": inserted,
        "duplicated": duplicated,
        "errors": errors,
        "endpoints_created": endpoints_created,
    }


def _upsert_endpoint(db: Session, item: dict[str, Any], project_id: int | None) -> ApiEndpoint | None:
    method = _safe_str(item.get("method"), 16).upper()
    host = _safe_str(item.get("host"), 255)
    template = _safe_str(item.get("path_template")) or _safe_str(item.get("path"))
    if not method or not host or not template:
        return None
    fp = _safe_str(item.get("fingerprint")) or ""
    endpoint = None
    if fp:
        endpoint = db.query(ApiEndpoint).filter(ApiEndpoint.fingerprint == fp).first()
    if endpoint is None:
        endpoint = (
            db.query(ApiEndpoint)
            .filter(
                ApiEndpoint.project_id == project_id,
                ApiEndpoint.method == method,
                ApiEndpoint.host == host,
                ApiEndpoint.path_template == template,
            )
            .first()
        )
    if endpoint is None:
        from app.services.endpoint_service import build_fingerprint

        endpoint = ApiEndpoint(
            fingerprint=fp or build_fingerprint(project_id, method, host, template),
            project_id=project_id,
            name=f"{method} {template}",
            method=method,
            host=host,
            path_template=template,
            category="未分类",
            importance="normal",
            notes="由流量自动创建，待人工完善业务信息",
        )
        db.add(endpoint)
        db.flush()
        endpoint._created_now = True  # type: ignore[attr-defined]
    else:
        endpoint._created_now = False  # type: ignore[attr-defined]

    endpoint.hit_count = int(endpoint.hit_count or 0) + 1
    endpoint.last_seen_at = utcnow()
    endpoint.updated_at = utcnow()

    # 参数：只新增不覆盖人工修正过的字段
    existing_params = {
        (p.location, p.name): p
        for p in db.query(ApiParameter)
        .filter(ApiParameter.endpoint_id == endpoint.id, ApiParameter.is_deleted.is_(False))
        .all()
    }
    for param in item.get("request_params") or []:
        if not isinstance(param, dict) or not param.get("name"):
            continue
        key = (str(param.get("location", "query")), str(param["name"]))
        row = existing_params.get(key)
        if row is None:
            row = ApiParameter(
                endpoint_id=endpoint.id,
                location=key[0],
                name=key[1],
                data_type=_safe_str(param.get("data_type"), 32) or "string",
                sample_value=_safe_str(param.get("sample_value"), 200),
                required_inferred=bool(param.get("required_inferred")),
                required_confirmed=None,
                is_sensitive=bool(param.get("is_sensitive")),
            )
            db.add(row)
            existing_params[key] = row
        elif not row.sample_value and param.get("sample_value"):
            row.sample_value = _safe_str(param.get("sample_value"), 200)

    # Schema：每条流量保留一份结构快照
    for direction, structure_key, example_key in (
        ("request", "request_structure", "request_body"),
        ("response", "response_structure", "response_body"),
    ):
        structure = item.get(structure_key)
        if not isinstance(structure, dict) or not structure:
            continue
        db.add(
            ApiSchema(
                endpoint_id=endpoint.id,
                direction=direction,
                content_type=_safe_str(item.get("content_type"), 64),
                structure=structure,
                example=_safe_str(item.get(example_key), 2000),
                source_flow_id=_safe_str(item.get("flow_id"), 64),
            )
        )
    return endpoint
