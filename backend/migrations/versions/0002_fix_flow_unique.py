"""修正原始流量唯一约束：由 (capture_id, client_id) 改为 flow_id 幂等。

早期约束把 client_id（常为空）纳入唯一键，导致同一录制会话只能入库一条流量，
后续所有真实接口上报都触发 UniqueViolation。幂等实际由 flow_id 的 unique 索引保证。
"""
from __future__ import annotations

from alembic import op

revision = "0002_fix_flow_unique"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE http_flows DROP CONSTRAINT IF EXISTS uq_flow_capture_client")
    else:
        # SQLite 需重建表才能删除约束；新建库已由模型生成正确结构，旧库尽力修复。
        try:
            with op.batch_alter_table("http_flows") as batch:
                batch.drop_constraint("uq_flow_capture_client", type_="unique")
        except Exception:
            pass


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE http_flows ADD CONSTRAINT uq_flow_capture_client "
            "UNIQUE (capture_id, client_id)"
        )
