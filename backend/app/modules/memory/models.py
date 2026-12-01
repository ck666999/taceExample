"""记忆 ORM：memory_unit。"""

from datetime import datetime
from decimal import Decimal

from app.infrastructure.db.base import (
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
)
from sqlalchemy import BigInteger, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class MemoryUnit(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "memory_unit"
    __table_args__ = (
        Index("idx_mem_user_status", "tenant_id", "user_id", "status"),
        Index("idx_mem_confidence", "tenant_id", "user_id", "confidence"),
        Index("idx_mem_expire", "expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_id: Mapped[str | None] = mapped_column(String(64))
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.500")
    )
    importance: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=3)
    source_message_id: Mapped[int | None] = mapped_column(BigInteger)
    last_hit_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    expires_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    ver: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
