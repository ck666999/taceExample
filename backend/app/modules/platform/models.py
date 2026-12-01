"""平台 ORM：ai_task / ai_call_log / outbox_event / audit_log。"""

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
from sqlalchemy import JSON, BigInteger, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class AiTask(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "ai_task"
    __table_args__ = (
        UniqueConstraint("tenant_id", "biz_key", name="uk_task_biz_key"),
        Index("idx_task_status", "biz_type", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    biz_type: Mapped[str] = mapped_column(String(32), nullable=False)
    biz_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error_msg: Mapped[str | None] = mapped_column(String(512))
    retry_cnt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    finished_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    created_by: Mapped[int | None] = mapped_column(BigInteger)


class AiCallLog(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "ai_call_log"
    __table_args__ = (
        Index("idx_call_tenant_time", "tenant_id", "created_at"),
        Index("idx_call_trace", "trace_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    scene: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_cny: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="SUCCESS")
    error_code: Mapped[str | None] = mapped_column(String(32))


class OutboxEvent(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "outbox_event"
    __table_args__ = (
        Index("idx_outbox_retry", "status", "next_retry_at"),
        Index("idx_outbox_aggregate", "aggregate_type", "aggregate_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(32), nullable=False)
    aggregate_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="NEW")
    retry_cnt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    sent_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))


class AuditLog(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("idx_audit_tenant_time", "tenant_id", "created_at"),
        Index("idx_audit_target", "target_type", "target_id"),
        Index("idx_audit_operator", "operator_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    operator_id: Mapped[int | None] = mapped_column(BigInteger)
    operator_role: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    before_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    trace_id: Mapped[str | None] = mapped_column(String(64))
