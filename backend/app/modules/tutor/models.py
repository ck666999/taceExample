"""智教小E ORM：conversation / message / chat_feedback。"""

from datetime import datetime
from typing import Any

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
)
from sqlalchemy import JSON, BigInteger, Index, Integer, String
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class Conversation(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "conversation"
    __table_args__ = (Index("idx_conv_user_time", "tenant_id", "user_id", "last_message_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    title: Mapped[str | None] = mapped_column(String(128))
    last_intent: Mapped[str | None] = mapped_column(String(16))
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_message_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    status: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=1)


class Message(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "message"
    __table_args__ = (
        Index("idx_msg_conv", "conversation_id", "id"),
        Index("idx_msg_trace", "trace_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(mysql.MEDIUMTEXT, nullable=False)
    intent: Mapped[str | None] = mapped_column(String(16))
    citations_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=0)
    trace_id: Mapped[str | None] = mapped_column(String(64))


class ChatFeedback(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "chat_feedback"
    __table_args__ = (
        Index("idx_feedback_message", "message_id"),
        Index("idx_feedback_status", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(512))
    corrected_answer: Mapped[str | None] = mapped_column(mysql.TEXT)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="NEW")
