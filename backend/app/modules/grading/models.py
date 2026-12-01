"""阅卷 ORM：grading_task / grading_review_log。"""

from datetime import datetime
from decimal import Decimal

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
)
from sqlalchemy import BigInteger, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class GradingTask(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "grading_task"
    __table_args__ = (
        UniqueConstraint("exam_id", "question_id", "shard_no", name="uk_exam_q_shard"),
        Index("idx_grading_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    question_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shard_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    total_cnt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    done_cnt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_cnt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_msg: Mapped[str | None] = mapped_column(String(512))
    started_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    finished_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))


class GradingReviewLog(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "grading_review_log"
    __table_args__ = (
        Index("idx_grl_answer", "answer_id"),
        Index("idx_grl_operator", "operator_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    answer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    before_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    after_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    operator_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
