"""add persona onboarding progress

Revision ID: d4b7a1e9c263
Revises: 6a4f9c2d8e31
Create Date: 2026-08-21 19:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d4b7a1e9c263"
down_revision: Union[str, None] = "6a4f9c2d8e31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agent_personas") as batch_op:
        batch_op.add_column(
            sa.Column("onboarding_step", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.create_check_constraint(
            "ck_agent_persona_onboarding_step",
            "onboarding_step BETWEEN 1 AND 7",
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_personas") as batch_op:
        batch_op.drop_constraint(
            "ck_agent_persona_onboarding_step",
            type_="check",
        )
        batch_op.drop_column("onboarding_step")
