"""试卷与考试 ORM：paper / paper_question / exam / exam_participant / answer_record。"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
)
from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class Paper(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "paper"
    __table_args__ = (Index("idx_paper_status", "tenant_id", "status", "deleted"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    grade_code: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_code: Mapped[str] = mapped_column(String(16), nullable=False)
    total_score: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0.00")
    )
    question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    structure_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column(BigInteger)


class PaperQuestion(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "paper_question"
    __table_args__ = (
        UniqueConstraint("paper_id", "sort_no", name="uk_paper_sort"),
        Index("idx_pq_question", "question_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    question_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)


class Exam(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "exam"
    __table_args__ = (
        Index("idx_exam_status_start", "tenant_id", "status", "start_at"),
        Index("idx_exam_paper", "paper_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="CREATED")
    start_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    end_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    grade_code: Mapped[str | None] = mapped_column(String(16))
    class_code: Mapped[str | None] = mapped_column(String(32))
    graded_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    created_by: Mapped[int | None] = mapped_column(BigInteger)


class ExamParticipant(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "exam_participant"
    __table_args__ = (
        UniqueConstraint("exam_id", "student_id", name="uk_exam_student"),
        Index("idx_participant_student", "student_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ASSIGNED")
    submitted_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    total_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))


class AnswerRecord(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "answer_record"
    __table_args__ = (
        UniqueConstraint("exam_id", "student_id", "question_id", name="uk_exam_student_question"),
        Index("idx_ar_exam_status", "exam_id", "grading_status"),
        Index("idx_ar_student", "student_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    question_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    answer: Mapped[str | None] = mapped_column(mysql.MEDIUMTEXT)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    change_cnt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_correct: Mapped[int | None] = mapped_column(mysql.TINYINT)
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    max_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    grading_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    rubric_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    grader_type: Mapped[str | None] = mapped_column(String(16))
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    submit_id: Mapped[str | None] = mapped_column(String(64))
