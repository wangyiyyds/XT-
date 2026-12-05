"""add founder persona onboarding

Revision ID: 6a4f9c2d8e31
Revises: c7d9e1f3a425
Create Date: 2026-08-21 16:30:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "6a4f9c2d8e31"
down_revision: Union[str, None] = "c7d9e1f3a425"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
JSON_TYPE = sa.JSON().with_variant(
    postgresql.JSONB(astext_type=sa.Text()),
    "postgresql",
)


def timestamp_columns() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch_op:
        batch_op.add_column(
            sa.Column("persona_completed_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.alter_column(
            "role_title",
            existing_type=sa.String(length=100),
            existing_nullable=False,
            server_default="",
        )
        batch_op.alter_column(
            "role_description",
            existing_type=sa.Text(),
            existing_nullable=False,
            server_default="",
        )

    agents = sa.table(
        "agents",
        sa.column("role_title", sa.String()),
        sa.column("role_description", sa.Text()),
    )
    op.execute(
        sa.update(agents)
        .where(
            agents.c.role_title == "专业内容创作者",
            agents.c.role_description == "以专业、真实、对受众有帮助的方式进行内容创作。",
        )
        .values(role_title="", role_description="")
    )

    op.create_table(
        "agent_personas",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("name", sa.String(length=100), server_default="我的创作角色", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("positioning_json", JSON_TYPE, nullable=False),
        sa.Column("proof_json", JSON_TYPE, nullable=False),
        sa.Column("story_json", JSON_TYPE, nullable=False),
        sa.Column("voice_json", JSON_TYPE, nullable=False),
        sa.Column("local_trust_json", JSON_TYPE, nullable=False),
        sa.Column("values_json", JSON_TYPE, nullable=False),
        sa.Column("compiled_description", sa.Text(), server_default="", nullable=False),
        sa.Column("version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        *timestamp_columns(),
        sa.CheckConstraint("version >= 0", name="ck_agent_persona_version_non_negative"),
        sa.CheckConstraint("status IN ('draft', 'active')", name="ck_agent_persona_status"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", name="uq_agent_persona_agent"),
    )
    op.create_index("ix_agent_personas_agent_id", "agent_personas", ["agent_id"])
    op.create_index("ix_agent_personas_status", "agent_personas", ["status"])

    op.create_table(
        "agent_persona_versions",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("persona_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", JSON_TYPE, nullable=False),
        sa.Column("compiled_description", sa.Text(), nullable=False),
        sa.Column("created_by_agent_id", PK_TYPE, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="ck_agent_persona_version_positive"),
        sa.ForeignKeyConstraint(["persona_id"], ["agent_personas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["created_by_agent_id"], ["agents.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("persona_id", "version", name="uq_agent_persona_version"),
    )
    op.create_index(
        "ix_agent_persona_versions_persona_id", "agent_persona_versions", ["persona_id"]
    )
    op.create_index(
        "ix_agent_persona_versions_agent_id", "agent_persona_versions", ["agent_id"]
    )


def downgrade() -> None:
    op.drop_table("agent_persona_versions")
    op.drop_table("agent_personas")
    with op.batch_alter_table("agents") as batch_op:
        batch_op.alter_column(
            "role_title",
            existing_type=sa.String(length=100),
            existing_nullable=False,
            server_default="专业内容创作者",
        )
        batch_op.alter_column(
            "role_description",
            existing_type=sa.Text(),
            existing_nullable=False,
            server_default="以专业、真实、对受众有帮助的方式进行内容创作。",
        )
        batch_op.drop_column("persona_completed_at")
