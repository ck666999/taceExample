"""xoe: conversation / message / memory_unit / chat_feedback

Revision ID: 0005_xoe
Revises: 0004_grading
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0005_xoe"
down_revision: str | None = "0004_grading"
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
        "conversation",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=True),
        sa.Column("last_intent", sa.String(length=16), nullable=True),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_message_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("status", sa.Integer(), nullable=False, server_default="1"),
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
    )
    op.create_index("ix_conversation_tenant_id", "conversation", ["tenant_id"])
    op.create_index(
        "idx_conv_user_time", "conversation", ["tenant_id", "user_id", "last_message_at"]
    )

    op.create_table(
        "message",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("conversation_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", mysql.MEDIUMTEXT(), nullable=False),
        sa.Column("intent", sa.String(length=16), nullable=True),
        sa.Column("citations_json", sa.JSON(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blocked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_message_tenant_id", "message", ["tenant_id"])
    op.create_index("idx_msg_conv", "message", ["conversation_id", "id"])
    op.create_index("idx_msg_trace", "message", ["trace_id"])

    op.create_table(
        "memory_unit",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding_id", sa.String(length=64), nullable=True),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=False, server_default="0.500"),
        sa.Column("importance", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("source_message_id", sa.BigInteger(), nullable=True),
        sa.Column("last_hit_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("expires_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
        sa.Column("ver", sa.Integer(), nullable=False, server_default="1"),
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
    )
    op.create_index("ix_memory_unit_tenant_id", "memory_unit", ["tenant_id"])
    op.create_index("idx_mem_user_status", "memory_unit", ["tenant_id", "user_id", "status"])
    op.create_index("idx_mem_confidence", "memory_unit", ["tenant_id", "user_id", "confidence"])
    op.create_index("idx_mem_expire", "memory_unit", ["expires_at"])

    op.create_table(
        "chat_feedback",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("comment", sa.String(length=512), nullable=True),
        sa.Column("corrected_answer", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="NEW"),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chat_feedback_tenant_id", "chat_feedback", ["tenant_id"])
    op.create_index("idx_feedback_message", "chat_feedback", ["message_id"])
    op.create_index("idx_feedback_status", "chat_feedback", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("chat_feedback")
    op.drop_table("memory_unit")
    op.drop_table("message")
    op.drop_table("conversation")
