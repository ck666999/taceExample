"""platform: ai_task / ai_call_log / outbox_event / audit_log

Revision ID: 0006_platform
Revises: 0005_xoe
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0006_platform"
down_revision: str | None = "0005_xoe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _created() -> sa.Column:
    return sa.Column(
        "created_at",
        mysql.DATETIME(fsp=3),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP(3)"),
    )


def upgrade() -> None:
    op.create_table(
        "ai_task",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("biz_type", sa.String(length=32), nullable=False),
        sa.Column("biz_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("payload_json", sa.JSON(), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("error_msg", sa.String(length=512), nullable=True),
        sa.Column("retry_cnt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("finished_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
        ),
        sa.Column(
            "updated_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3)"),
        ),
        sa.Column("deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "biz_key", name="uk_task_biz_key"),
    )
    op.create_index("ix_ai_task_tenant_id", "ai_task", ["tenant_id"])
    op.create_index("idx_task_status", "ai_task", ["biz_type", "status"])

    op.create_table(
        "ai_call_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("scene", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_cny", sa.Numeric(10, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="SUCCESS"),
        sa.Column("error_code", sa.String(length=32), nullable=True),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_call_log_tenant_id", "ai_call_log", ["tenant_id"])
    op.create_index("idx_call_tenant_time", "ai_call_log", ["tenant_id", "created_at"])
    op.create_index("idx_call_trace", "ai_call_log", ["trace_id"])

    op.create_table(
        "outbox_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_type", sa.String(length=32), nullable=False),
        sa.Column("aggregate_id", sa.BigInteger(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="NEW"),
        sa.Column("retry_cnt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("sent_at", mysql.DATETIME(fsp=3), nullable=True),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outbox_event_tenant_id", "outbox_event", ["tenant_id"])
    op.create_index("idx_outbox_retry", "outbox_event", ["status", "next_retry_at"])
    op.create_index("idx_outbox_aggregate", "outbox_event", ["aggregate_type", "aggregate_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("operator_id", sa.BigInteger(), nullable=True),
        sa.Column("operator_role", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=True),
        sa.Column("before_json", sa.JSON(), nullable=True),
        sa.Column("after_json", sa.JSON(), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_tenant_id", "audit_log", ["tenant_id"])
    op.create_index("idx_audit_tenant_time", "audit_log", ["tenant_id", "created_at"])
    op.create_index("idx_audit_target", "audit_log", ["target_type", "target_id"])
    op.create_index("idx_audit_operator", "audit_log", ["operator_id", "created_at"])


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("outbox_event")
    op.drop_table("ai_call_log")
    op.drop_table("ai_task")
