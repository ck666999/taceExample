"""paper: add description column

Revision ID: 0008_paper_description
Revises: 0007_align_flags_comments
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_paper_description"
down_revision: str | None = "0007_align_flags_comments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("paper", sa.Column("description", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("paper", "description")
