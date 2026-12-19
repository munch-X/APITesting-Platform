"""新增运行日志表 system_logs：平台日志默认落库。

Revision ID: 0004_system_logs
Revises: 0003_system_settings
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import JSON, BigInteger, Column, DateTime, Integer, String, Text, inspect
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_system_logs"
down_revision = "0003_system_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "system_logs" in inspect(bind).get_table_names():
        return
    json_type = JSONB if bind.dialect.name == "postgresql" else JSON
    pk_type = BigInteger().with_variant(Integer, "sqlite")
    op.create_table(
        "system_logs",
        Column("id", pk_type, primary_key=True, autoincrement=True),
        Column("created_at", DateTime, nullable=False, index=True),
        Column("updated_at", DateTime, nullable=False),
        Column("level", String(16), nullable=False, index=True),
        Column("logger", String(128), nullable=False, default=""),
        Column("message", Text, nullable=False),
        Column("context", json_type, nullable=False, default=dict),
    )
    op.create_index("ix_system_log_level_time", "system_logs", ["level", "created_at"])
    op.create_index("ix_system_log_logger", "system_logs", ["logger"])


def downgrade() -> None:
    bind = op.get_bind()
    if "system_logs" in inspect(bind).get_table_names():
        op.drop_table("system_logs")
