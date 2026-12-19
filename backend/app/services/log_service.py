"""运行日志服务：保留期清理，启动与 API 共用同一实现。"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.db.base import utcnow
from app.db.models import SystemLog


def purge(db: Session, days: int | None = None) -> int:
    """删除 days 天前的运行日志，返回删除条数。"""
    days = settings.LOG_RETENTION_DAYS if days is None else days
    cutoff = utcnow() - timedelta(days=days)
    deleted = (
        db.query(SystemLog)
        .filter(SystemLog.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted)
