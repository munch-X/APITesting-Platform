"""基线迁移：创建全部 19 张业务表。

采用 DeclarativeBase 元数据作为唯一事实来源，避免手写 DDL 与模型漂移。
后续变更请用 `alembic revision --autogenerate` 生成增量迁移。

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-16
"""
from __future__ import annotations

from alembic import op

from app.db.base import Base
from app.db import models  # noqa: F401

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
