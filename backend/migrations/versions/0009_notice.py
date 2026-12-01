"""notice: notice / notice_read

Revision ID: 0009_notice
Revises: 0008_paper_description
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0009_notice"
down_revision: str | None = "0008_paper_description"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notice",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False, server_default="ALL"),
        sa.Column("grade_code", sa.String(length=16), nullable=True),
        sa.Column("class_code", sa.String(length=32), nullable=True),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="PUBLISHED"
        ),
        sa.Column("publisher_id", sa.BigInteger(), nullable=False),
        sa.Column("published_at", mysql.DATETIME(fsp=3), nullable=True),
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
        sa.Column("deleted", mysql.TINYINT(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        comment="通知公告",
    )
    op.create_index("ix_notice_tenant_id", "notice", ["tenant_id"])
    op.create_index("idx_notice_status", "notice", ["tenant_id", "status", "deleted"])

    op.create_table(
        "notice_read",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("notice_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("notice_id", "user_id", name="uk_notice_user"),
        comment="通知已读回执",
    )
    op.create_index("ix_notice_read_tenant_id", "notice_read", ["tenant_id"])
    op.create_index(
        "idx_notice_read_user", "notice_read", ["tenant_id", "user_id"]
    )


def downgrade() -> None:
    op.drop_table("notice_read")
    op.drop_table("notice")
