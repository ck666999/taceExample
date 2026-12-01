"""0010_add_tenant_quota

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-30

二期新增：sys_tenant 加 ai_token_daily_limit（默认 200000 tokens / 自然日）。
"""

from alembic import op
import sqlalchemy as sa


revision: str = "0010_add_tenant_quota"
down_revision: str | None = "0009_notice"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sys_tenant",
        sa.Column(
            "ai_token_daily_limit",
            sa.BigInteger,
            nullable=False,
            server_default=sa.text("200000"),
            comment="租户每日 AI token 配额（自然日重置）",
        ),
    )


def downgrade() -> None:
    op.drop_column("sys_tenant", "ai_token_daily_limit")
