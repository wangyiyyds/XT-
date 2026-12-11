"""add publish_preferences table (per-agent one-click publish platform switches)

Revision ID: c4e9a1b7d382
Revises: b8d4f0e2a175
Create Date: 2026-12-10 23:30:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c4e9a1b7d382"
down_revision: Union[str, None] = "b8d4f0e2a175"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "publish_preferences",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column(
            "platforms_json",
            JSON_TYPE,
            server_default=sa.text("('{}')"),
            nullable=False,
        ),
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
        sa.UniqueConstraint("agent_id", name="uq_publish_preference_agent"),
    )
    # unique=True 对齐模型列上的 unique+index 语义，否则 alembic check 判定漂移
    op.create_index(
        "ix_publish_preferences_agent_id", "publish_preferences", ["agent_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_publish_preferences_agent_id", table_name="publish_preferences")
    op.drop_table("publish_preferences")
