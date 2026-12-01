"""题目域 ORM 映射：字段与迁移脚本、OpenAPI 契约保持三处一致。"""

from app.infrastructure.db.base import Base, SoftDeleteMixin, TenantMixin, TimestampMixin
from sqlalchemy import (
    DECIMAL,
    BigInteger,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class Question(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "question"
    __table_args__ = (
        Index("idx_q_filter", "tenant_id", "subject_code", "type_code", "difficulty", "deleted"),
        Index("idx_q_grade", "tenant_id", "grade_code", "deleted"),
        Index("idx_q_life", "tenant_id", "lifecycle_status", "deleted"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    analysis: Mapped[str | None] = mapped_column(Text)
    grade_code: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_code: Mapped[str] = mapped_column(String(16), nullable=False)
    type_code: Mapped[str] = mapped_column(String(16), nullable=False)
    difficulty: Mapped[float] = mapped_column(DECIMAL(3, 2), nullable=False, default=0.5)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    src_file_id: Mapped[int | None] = mapped_column(BigInteger)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    lifecycle_status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    created_by: Mapped[int | None] = mapped_column(BigInteger)


class QuestionOption(Base):
    __tablename__ = "question_option"
    __table_args__ = (UniqueConstraint("question_id", "opt_key", name="uk_q_opt"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    opt_key: Mapped[str] = mapped_column(String(8), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=0)
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class KnowledgePoint(TenantMixin, SoftDeleteMixin, Base):
    __tablename__ = "knowledge_point"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uk_kp_code"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    subject_code: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(BigInteger)
    level: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=1)
    is_atomic: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=0)


class QuestionKnowledge(Base):
    __tablename__ = "question_knowledge"
    __table_args__ = (UniqueConstraint("question_id", "kp_id", name="uk_q_kp"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    kp_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    weight: Mapped[float] = mapped_column(DECIMAL(3, 2), nullable=False, default=1.0)
