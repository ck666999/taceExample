"""grading: grading_task / grading_review_log

Revision ID: 0004_grading
Revises: 0003_paper_exam
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0004_grading"
down_revision: str | None = "0003_paper_exam"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "grading_task",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("exam_id", sa.BigInteger(), nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("shard_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("total_cnt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("done_cnt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_cnt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_msg", sa.String(length=512), nullable=True),
        sa.Column("started_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("finished_at", mysql.DATETIME(fsp=3), nullable=True),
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
        sa.UniqueConstraint(
            "exam_id", "question_id", "shard_no", name="uk_exam_q_shard"
        ),
    )
    op.create_index("ix_grading_task_tenant_id", "grading_task", ["tenant_id"])
    op.create_index("idx_grading_status", "grading_task", ["status"])

    op.create_table(
        "grading_review_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("answer_id", sa.BigInteger(), nullable=False),
        sa.Column("before_score", sa.Numeric(5, 2), nullable=True),
        sa.Column("after_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("operator_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_grading_review_log_tenant_id", "grading_review_log", ["tenant_id"])
    op.create_index("idx_grl_answer", "grading_review_log", ["answer_id"])
    op.create_index("idx_grl_operator", "grading_review_log", ["operator_id", "created_at"])


def downgrade() -> None:
    op.drop_table("grading_review_log")
    op.drop_table("grading_task")
