"""raise default monthly quota to 200

Revision ID: f2a4c6d8e019
Revises: e31f4a7c902d
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "f2a4c6d8e019"
down_revision: Union[str, None] = "e31f4a7c902d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Preserve any explicitly customized quota and only raise the former default.
    op.execute(
        sa.text("UPDATE agents SET monthly_quota = 200 WHERE monthly_quota = 20")
    )


def downgrade() -> None:
    # The migration cannot distinguish an upgraded default from an explicitly
    # configured quota of 200, so a rollback must not reduce customer quotas.
    pass
