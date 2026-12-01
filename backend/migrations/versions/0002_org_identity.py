"""org identity: sys_tenant / sys_user / sys_file

Revision ID: 0002_org_identity
Revises: 0001_init_question
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0002_org_identity"
down_revision: str | None = "0001_init_question"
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
        "sys_tenant",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=True),
        sa.Column("status", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("config_json", sa.JSON(), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uk_tenant_code"),
    )

    op.create_table(
        "sys_user",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("account", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("role_code", sa.String(length=32), nullable=False),
        sa.Column("grade_code", sa.String(length=16), nullable=True),
        sa.Column("class_code", sa.String(length=32), nullable=True),
        sa.Column("status", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_login_at", mysql.DATETIME(fsp=3), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "account", name="uk_user_account"),
    )
    op.create_index("ix_sys_user_tenant_id", "sys_user", ["tenant_id"])
    op.create_index("idx_user_role", "sys_user", ["tenant_id", "role_code"])
    op.create_index("idx_user_class", "sys_user", ["tenant_id", "class_code"])

    op.create_table(
        "sys_file",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("biz_type", sa.String(length=32), nullable=False, server_default="OTHER"),
        sa.Column("object_key", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=128), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.CHAR(length=64), nullable=True),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Integer(), nullable=False, server_default="1"),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("object_key", name="uk_file_object_key"),
    )
    op.create_index("ix_sys_file_tenant_id", "sys_file", ["tenant_id"])
    op.create_index("idx_file_sha", "sys_file", ["tenant_id", "sha256"])


def downgrade() -> None:
    op.drop_table("sys_file")
    op.drop_table("sys_user")
    op.drop_table("sys_tenant")
