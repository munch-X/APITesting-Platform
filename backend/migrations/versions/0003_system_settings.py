"""新增系统级可写配置表（界面文案/演示账号等）。

Revision ID: 0003_system_settings
Revises: 0002_fix_flow_unique
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import JSON, Column, DateTime, String, inspect
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_system_settings"
down_revision = "0002_fix_flow_unique"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "system_settings" in inspect(bind).get_table_names():
        return
    json_type = JSONB if bind.dialect.name == "postgresql" else JSON
    op.create_table(
        "system_settings",
        Column("key", String(64), primary_key=True),
        Column("value", json_type, nullable=False, default=dict),
        Column("created_at", DateTime, nullable=False),
        Column("updated_at", DateTime, nullable=False),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if "system_settings" in inspect(bind).get_table_names():
        op.drop_table("system_settings")
