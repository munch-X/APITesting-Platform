"""审计日志服务。"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    actor: str = "system",
    resource_type: str = "",
    resource_id: str | int = "",
    detail: dict[str, Any] | None = None,
    ip: str = "",
) -> AuditLog:
    entry = AuditLog(
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        detail=detail or {},
        ip=ip,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
