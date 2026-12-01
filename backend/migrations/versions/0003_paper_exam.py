"""paper & exam: paper / paper_question / exam / exam_participant / answer_record

Revision ID: 0003_paper_exam
Revises: 0002_org_identity
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0003_paper_exam"
down_revision: str | None = "0002_org_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    op.create_table(
        "paper",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("grade_code", sa.String(length=16), nullable=False),
        sa.Column("subject_code", sa.String(length=16), nullable=False),
        sa.Column("total_score", sa.Numeric(6, 2), nullable=False, server_default="0.00"),
        sa.Column("question_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="DRAFT"),
        sa.Column("structure_json", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_paper_tenant_id", "paper", ["tenant_id"])
    op.create_index("idx_paper_status", "paper", ["tenant_id", "status", "deleted"])

    op.create_table(
        "paper_question",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("paper_id", sa.BigInteger(), nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column("score", sa.Numeric(5, 2), nullable=False),
        sa.Column("sort_no", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("snapshot_hash", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("paper_id", "sort_no", name="uk_paper_sort"),
    )
    op.create_index("ix_paper_question_tenant_id", "paper_question", ["tenant_id"])
    op.create_index("idx_pq_question", "paper_question", ["question_id"])

    op.create_table(
        "exam",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("paper_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="CREATED"),
        sa.Column("start_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("end_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("grade_code", sa.String(length=16), nullable=True),
        sa.Column("class_code", sa.String(length=32), nullable=True),
        sa.Column("graded_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exam_tenant_id", "exam", ["tenant_id"])
    op.create_index("idx_exam_status_start", "exam", ["tenant_id", "status", "start_at"])
    op.create_index("idx_exam_paper", "exam", ["paper_id"])

    op.create_table(
        "exam_participant",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("exam_id", sa.BigInteger(), nullable=False),
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ASSIGNED"),
        sa.Column("submitted_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("total_score", sa.Numeric(6, 2), nullable=True),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exam_id", "student_id", name="uk_exam_student"),
    )
    op.create_index("ix_exam_participant_tenant_id", "exam_participant", ["tenant_id"])
    op.create_index("idx_participant_student", "exam_participant", ["student_id"])

    op.create_table(
        "answer_record",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("exam_id", sa.BigInteger(), nullable=False),
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column("answer", mysql.MEDIUMTEXT(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("change_cnt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_correct", sa.Integer(), nullable=True),
        sa.Column("score", sa.Numeric(5, 2), nullable=True),
        sa.Column("max_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("grading_status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("rubric_json", sa.JSON(), nullable=True),
        sa.Column("grader_type", sa.String(length=16), nullable=True),
        sa.Column("reviewed_by", sa.BigInteger(), nullable=True),
        sa.Column("reviewed_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("submit_id", sa.String(length=64), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "exam_id", "student_id", "question_id", name="uk_exam_student_question"
        ),
    )
    op.create_index("ix_answer_record_tenant_id", "answer_record", ["tenant_id"])
    op.create_index("idx_ar_exam_status", "answer_record", ["exam_id", "grading_status"])
    op.create_index("idx_ar_student", "answer_record", ["student_id", "created_at"])


def downgrade() -> None:
    op.drop_table("answer_record")
    op.drop_table("exam_participant")
    op.drop_table("exam")
    op.drop_table("paper_question")
    op.drop_table("paper")
