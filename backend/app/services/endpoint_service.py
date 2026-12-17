"""接口资产服务：指纹、人工审核、参数确认、导入导出。"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.db.models import ApiEndpoint, ApiParameter, ApiSchema


def build_fingerprint(project_id: int | None, method: str, host: str, path_template: str) -> str:
    raw = f"{project_id or 0}|{method.upper()}|{host.lower()}|{path_template}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def get_endpoint(db: Session, endpoint_id: int) -> ApiEndpoint:
    endpoint = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.id == endpoint_id, ApiEndpoint.is_deleted.is_(False))
        .first()
    )
    if endpoint is None:
        raise NotFoundError("接口资产不存在")
    return endpoint


def update_metadata(db: Session, endpoint_id: int, data: dict[str, Any]) -> ApiEndpoint:
    endpoint = get_endpoint(db, endpoint_id)
    allowed = {
        "name", "category", "tags", "owner", "importance", "version", "status", "notes",
        "ai_category", "ai_reviewed",
    }
    for key, value in data.items():
        if key in allowed and value is not None:
            setattr(endpoint, key, value)
    db.add(endpoint)
    db.commit()
    db.refresh(endpoint)
    return endpoint


def review_path_template(db: Session, endpoint_id: int, path_template: str) -> ApiEndpoint:
    """人工修正动态路径模板；检测与其他接口指纹冲突。"""
    endpoint = get_endpoint(db, endpoint_id)
    if not path_template.startswith("/"):
        raise ValidationAppError("路径模板必须以 / 开头")
    new_fp = build_fingerprint(
        endpoint.project_id, endpoint.method, endpoint.host, path_template
    )
    conflict = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.fingerprint == new_fp, ApiEndpoint.id != endpoint_id)
        .first()
    )
    if conflict:
        raise ConflictError(f"修正后的指纹与接口 #{conflict.id} 冲突")
    endpoint.path_template = path_template
    endpoint.fingerprint = new_fp
    db.add(endpoint)
    db.commit()
    db.refresh(endpoint)
    return endpoint


def confirm_parameter(
    db: Session, endpoint_id: int, param_id: int, *, required: bool | None,
    data_type: str | None = None, description: str | None = None,
) -> ApiParameter:
    get_endpoint(db, endpoint_id)
    param = (
        db.query(ApiParameter)
        .filter(ApiParameter.id == param_id, ApiParameter.endpoint_id == endpoint_id)
        .first()
    )
    if param is None:
        raise NotFoundError("参数不存在")
    param.required_confirmed = required
    if data_type:
        param.data_type = data_type
    if description is not None:
        param.description = description
    db.add(param)
    db.commit()
    db.refresh(param)
    return param


def export_endpoints(db: Session, ids: list[int] | None = None) -> list[dict[str, Any]]:
    query = db.query(ApiEndpoint).filter(ApiEndpoint.is_deleted.is_(False))
    if ids:
        query = query.filter(ApiEndpoint.id.in_(ids))
    endpoints = query.all()
    result: list[dict[str, Any]] = []
    for ep in endpoints:
        result.append(
            {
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
                "notes": ep.notes,
                "parameters": [
                    {
                        "location": p.location,
                        "name": p.name,
                        "data_type": p.data_type,
                        "sample_value": p.sample_value,
                        "required_inferred": p.required_inferred,
                        "required_confirmed": p.required_confirmed,
                        "description": p.description,
                    }
                    for p in ep.parameters
                    if not p.is_deleted
                ],
            }
        )
    return result


def import_endpoints(db: Session, items: list[dict[str, Any]]) -> dict[str, int]:
    """按指纹幂等导入接口资产。"""
    created = 0
    updated = 0
    for item in items:
        try:
            method = str(item.get("method", "")).upper()
            host = str(item.get("host", ""))
            template = str(item.get("path_template", ""))
            if not method or not host or not template:
                continue
            fp = build_fingerprint(None, method, host, template)
            ep = db.query(ApiEndpoint).filter(ApiEndpoint.fingerprint == fp).first()
            if ep is None:
                ep = ApiEndpoint(
                    fingerprint=fp,
                    name=str(item.get("name") or f"{method} {template}"),
                    method=method,
                    host=host,
                    path_template=template,
                    category=str(item.get("category") or "未分类"),
                    tags=item.get("tags") or [],
                    owner=str(item.get("owner") or ""),
                    importance=str(item.get("importance") or "normal"),
                    version=str(item.get("version") or "1.0"),
                    status=str(item.get("status") or "active"),
                    notes=str(item.get("notes") or ""),
                )
                db.add(ep)
                db.flush()
                created += 1
            else:
                for key in ("name", "category", "tags", "owner", "importance", "version", "status", "notes"):
                    if key in item:
                        setattr(ep, key, item[key])
                updated += 1
            for p in item.get("parameters") or []:
                exists = (
                    db.query(ApiParameter)
                    .filter(
                        ApiParameter.endpoint_id == ep.id,
                        ApiParameter.location == p.get("location"),
                        ApiParameter.name == p.get("name"),
                    )
                    .first()
                )
                if exists is None:
                    db.add(
                        ApiParameter(
                            endpoint_id=ep.id,
                            location=str(p.get("location", "query")),
                            name=str(p.get("name", "")),
                            data_type=str(p.get("data_type", "string")),
                            sample_value=str(p.get("sample_value") or ""),
                            required_inferred=bool(p.get("required_inferred")),
                            required_confirmed=p.get("required_confirmed"),
                            description=str(p.get("description") or ""),
                        )
                    )
        except Exception:
            db.rollback()
    db.commit()
    return {"created": created, "updated": updated}
