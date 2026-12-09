"""add lexiang sources and external document columns

Revision ID: a1c5e7f93b20
Revises: f4a9c1e2d730
Create Date: 2026-12-05 12:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a1c5e7f93b20"
down_revision: Union[str, None] = "f4a9c1e2d730"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
JSON_TYPE = sa.JSON().with_variant(
    postgresql.JSONB(astext_type=sa.Text()),
    "postgresql",
)


def upgrade() -> None:
    op.create_table(
        "lexiang_sources",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("space_id", sa.String(length=64), nullable=False),
        sa.Column("team_id", sa.String(length=64), server_default="", nullable=False),
        sa.Column("space_name", sa.String(length=200), server_default="", nullable=False),
        sa.Column("knowledge_base_id", PK_TYPE, nullable=False),
        sa.Column("created_by_agent_id", PK_TYPE, nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("sync_state", sa.String(length=20), server_default="idle", nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_mode", sa.String(length=20), server_default="incremental", nullable=False),
        sa.Column("watermark_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("stats_json", JSON_TYPE, server_default=sa.text("'{}'"), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_agent_id"],
            ["agents.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("space_id", name="uq_lexiang_sources_space_id"),
    )
    op.create_index("ix_lexiang_sources_space_id", "lexiang_sources", ["space_id"])
    op.create_index(
        "ix_lexiang_sources_knowledge_base_id",
        "lexiang_sources",
        ["knowledge_base_id"],
    )
    op.create_index("ix_lexiang_sources_status", "lexiang_sources", ["status"])
    op.create_index("ix_lexiang_sources_sync_state", "lexiang_sources", ["sync_state"])

    op.add_column(
        "knowledge_documents",
        sa.Column("external_source", sa.String(length=20), server_default="", nullable=False),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column("external_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column("external_updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.create_unique_constraint(
            "uq_knowledge_documents_external",
            ["external_source", "external_id"],
        )
    op.create_index(
        "ix_knowledge_documents_external",
        "knowledge_documents",
        ["knowledge_base_id", "external_source"],
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_documents_external", table_name="knowledge_documents")
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.drop_constraint("uq_knowledge_documents_external", type_="unique")
    op.drop_column("knowledge_documents", "external_updated_at")
    op.drop_column("knowledge_documents", "external_id")
    op.drop_column("knowledge_documents", "external_source")
    op.drop_index("ix_lexiang_sources_sync_state", table_name="lexiang_sources")
    op.drop_index("ix_lexiang_sources_status", table_name="lexiang_sources")
    op.drop_index("ix_lexiang_sources_knowledge_base_id", table_name="lexiang_sources")
    op.drop_index("ix_lexiang_sources_space_id", table_name="lexiang_sources")
    op.drop_table("lexiang_sources")
