"""add agent runtime status

Revision ID: c7d9e1f3a425
Revises: a6b8d2f4c913
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c7d9e1f3a425"
down_revision: Union[str, None] = "a6b8d2f4c913"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch_op:
        batch_op.add_column(
            sa.Column(
                "runtime_enabled",
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("runtime_status_changed_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "runtime_status_changed_by_agent_id",
                sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
                nullable=True,
            )
        )
        batch_op.create_index(
            op.f("ix_agents_runtime_enabled"),
            ["runtime_enabled"],
            unique=False,
        )
        batch_op.create_foreign_key(
            "fk_agents_runtime_status_changed_by_agent_id",
            "agents",
            ["runtime_status_changed_by_agent_id"],
            ["id"],
            ondelete="SET NULL",
        )

    agents = sa.table(
        "agents",
        sa.column("status", sa.String()),
        sa.column("runtime_enabled", sa.Boolean()),
    )
    op.execute(
        sa.update(agents).where(agents.c.status == "pending").values(runtime_enabled=False)
    )


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch_op:
        batch_op.drop_constraint(
            "fk_agents_runtime_status_changed_by_agent_id",
            type_="foreignkey",
        )
        batch_op.drop_index(op.f("ix_agents_runtime_enabled"))
        batch_op.drop_column("runtime_status_changed_by_agent_id")
        batch_op.drop_column("runtime_status_changed_at")
        batch_op.drop_column("runtime_enabled")
