"""add password reset security fields

Revision ID: a6b8d2f4c913
Revises: f2a4c6d8e019
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a6b8d2f4c913"
down_revision: Union[str, None] = "f2a4c6d8e019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("auth_version", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "verification_codes",
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("verification_codes", "attempt_count")
    op.drop_column("agents", "auth_version")
