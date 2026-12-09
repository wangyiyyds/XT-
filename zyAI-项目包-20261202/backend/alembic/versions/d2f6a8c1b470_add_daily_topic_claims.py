"""add daily_topic_claims occupancy table

Revision ID: d2f6a8c1b470
Revises: b3e8a1c47d52
Create Date: 2026-12-05 18:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2f6a8c1b470"
down_revision: Union[str, None] = "b3e8a1c47d52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "daily_topic_claims",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("task_date", sa.Date(), nullable=False),
        sa.Column("topic_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "task_date", name="uq_daily_topic_claims_agent_date"),
    )
    op.create_index("ix_daily_topic_claims_agent_id", "daily_topic_claims", ["agent_id"])
    op.create_index("ix_daily_topic_claims_task_date", "daily_topic_claims", ["task_date"])


def downgrade() -> None:
    op.drop_index("ix_daily_topic_claims_task_date", table_name="daily_topic_claims")
    op.drop_index("ix_daily_topic_claims_agent_id", table_name="daily_topic_claims")
    op.drop_table("daily_topic_claims")
