"""身份与组织 ORM：sys_tenant / sys_user / sys_file。"""

from datetime import datetime
from typing import Any

from app.infrastructure.db.base import (
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
)
from sqlalchemy import CHAR, JSON, BigInteger, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column


class SysTenant(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "sys_tenant"
    __table_args__ = (UniqueConstraint("code", name="uk_tenant_code"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=1)
    config_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # 二期新增：租户级 AI token 配额（默认 200_000 / 自然日）
    ai_token_daily_limit: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=200_000,
        server_default="200000",
        comment="租户每日 AI token 配额（自然日重置）",
    )


class SysUser(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "sys_user"
    __table_args__ = (
        UniqueConstraint("tenant_id", "account", name="uk_user_account"),
        Index("idx_user_role", "tenant_id", "role_code"),
        Index("idx_user_class", "tenant_id", "class_code"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    role_code: Mapped[str] = mapped_column(String(32), nullable=False)
    grade_code: Mapped[str | None] = mapped_column(String(16))
    class_code: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=1)
    last_login_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3))


class SysFile(TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "sys_file"
    __table_args__ = (
        UniqueConstraint("object_key", name="uk_file_object_key"),
        Index("idx_file_sha", "tenant_id", "sha256"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    biz_type: Mapped[str] = mapped_column(String(32), nullable=False, default="OTHER")
    object_key: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256: Mapped[str | None] = mapped_column(CHAR(64))
    uploaded_by: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False, default=1)
