"""通知与已读回执 ORM。"""

from datetime import datetime

from app.infrastructure.db.base import (
    Base,
    CreatedAtMixin,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
)
from sqlalchemy import BigInteger, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class Notice(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "notice"
    __table_args__ = (Index("idx_notice_status", "tenant_id", "status", "deleted"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="ALL")
    grade_code: Mapped[str | None] = mapped_column(String(16))
    class_code: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PUBLISHED")
    publisher_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))


class NoticeRead(TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "notice_read"
    __table_args__ = (
        UniqueConstraint("notice_id", "user_id", name="uk_notice_user"),
        Index("idx_notice_read_user", "tenant_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    notice_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
