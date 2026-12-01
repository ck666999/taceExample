"""init question domain

Revision ID: 0001_init_question
Revises:
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0001_init_question"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "question",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("analysis", sa.Text(), nullable=True),
        sa.Column("grade_code", sa.String(length=16), nullable=False),
        sa.Column("subject_code", sa.String(length=16), nullable=False),
        sa.Column("type_code", sa.String(length=16), nullable=False),
        sa.Column("difficulty", sa.DECIMAL(3, 2), nullable=False, server_default="0.50"),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("src_file_id", sa.BigInteger(), nullable=True),
        sa.Column("quality_status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("lifecycle_status", sa.String(length=16), nullable=False, server_default="DRAFT"),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            mysql.DATETIME(fsp=3),
            server_default=sa.text("CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3)"),
            nullable=False,
        ),
        sa.Column("deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_question_tenant_id", "question", ["tenant_id"])
    op.create_index(
        "idx_q_filter",
        "question",
        ["tenant_id", "subject_code", "type_code", "difficulty", "deleted"],
    )
    op.create_index("idx_q_grade", "question", ["tenant_id", "grade_code", "deleted"])
    op.create_index("idx_q_life", "question", ["tenant_id", "lifecycle_status", "deleted"])

    op.create_table(
        "question_option",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column("opt_key", sa.String(length=8), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("is_correct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("question_id", "opt_key", name="uk_q_opt"),
    )
    op.create_index("ix_question_option_question_id", "question_option", ["question_id"])

    op.create_table(
        "knowledge_point",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("subject_code", sa.String(length=16), nullable=False),
        sa.Column("parent_id", sa.BigInteger(), nullable=True),
        sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_atomic", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "code", name="uk_kp_code"),
    )
    op.create_index("ix_knowledge_point_tenant_id", "knowledge_point", ["tenant_id"])

    op.create_table(
        "question_knowledge",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column("kp_id", sa.BigInteger(), nullable=False),
        sa.Column("weight", sa.DECIMAL(3, 2), nullable=False, server_default="1.00"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("question_id", "kp_id", name="uk_q_kp"),
    )
    op.create_index("ix_question_knowledge_question_id", "question_knowledge", ["question_id"])
    op.create_index("ix_question_knowledge_kp_id", "question_knowledge", ["kp_id"])


def downgrade() -> None:
    op.drop_table("question_knowledge")
    op.drop_table("knowledge_point")
    op.drop_table("question_option")
    op.drop_table("question")
