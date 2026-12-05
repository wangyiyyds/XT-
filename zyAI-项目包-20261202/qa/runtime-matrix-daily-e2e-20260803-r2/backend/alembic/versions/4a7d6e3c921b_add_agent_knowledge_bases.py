"""add agent knowledge bases

Revision ID: 4a7d6e3c921b
Revises: c89ec170b76b
Create Date: 2026-07-29 16:30:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "4a7d6e3c921b"
down_revision: Union[str, None] = "c89ec170b76b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
JSON_TYPE = sa.JSON().with_variant(
    postgresql.JSONB(astext_type=sa.Text()),
    "postgresql",
)


def upgrade() -> None:
    op.create_table(
        "knowledge_bases",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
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
        sa.UniqueConstraint("agent_id", "name", name="uq_knowledge_base_agent_name"),
    )
    op.create_index("ix_knowledge_bases_agent_id", "knowledge_bases", ["agent_id"])
    op.create_index("ix_knowledge_bases_status", "knowledge_bases", ["status"])

    op.create_table(
        "knowledge_documents",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("knowledge_base_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=20), server_default="text", nullable=False),
        sa.Column("source_label", sa.String(length=500), server_default="", nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="ready", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("char_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("chunk_count", sa.Integer(), server_default="0", nullable=False),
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
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_knowledge_documents_agent_id",
        "knowledge_documents",
        ["agent_id"],
    )
    op.create_index(
        "ix_knowledge_documents_knowledge_base_id",
        "knowledge_documents",
        ["knowledge_base_id"],
    )
    op.create_index(
        "ix_knowledge_documents_status",
        "knowledge_documents",
        ["status"],
    )
    op.create_index(
        "ix_knowledge_documents_owner_base",
        "knowledge_documents",
        ["agent_id", "knowledge_base_id"],
    )

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("knowledge_base_id", PK_TYPE, nullable=False),
        sa.Column("knowledge_document_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_document_id"],
            ["knowledge_documents.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "knowledge_document_id",
            "chunk_index",
            name="uq_knowledge_document_chunk_index",
        ),
    )
    op.create_index("ix_knowledge_chunks_agent_id", "knowledge_chunks", ["agent_id"])
    op.create_index(
        "ix_knowledge_chunks_knowledge_base_id",
        "knowledge_chunks",
        ["knowledge_base_id"],
    )
    op.create_index(
        "ix_knowledge_chunks_knowledge_document_id",
        "knowledge_chunks",
        ["knowledge_document_id"],
    )
    op.create_index(
        "ix_knowledge_chunks_owner_base",
        "knowledge_chunks",
        ["agent_id", "knowledge_base_id"],
    )

    op.add_column(
        "topics",
        sa.Column(
            "knowledge_base_ids_json",
            JSON_TYPE,
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "topics",
        sa.Column(
            "knowledge_usage_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("topics", "knowledge_usage_json")
    op.drop_column("topics", "knowledge_base_ids_json")
    op.drop_index("ix_knowledge_chunks_owner_base", table_name="knowledge_chunks")
    op.drop_index(
        "ix_knowledge_chunks_knowledge_document_id",
        table_name="knowledge_chunks",
    )
    op.drop_index(
        "ix_knowledge_chunks_knowledge_base_id",
        table_name="knowledge_chunks",
    )
    op.drop_index("ix_knowledge_chunks_agent_id", table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_index(
        "ix_knowledge_documents_owner_base",
        table_name="knowledge_documents",
    )
    op.drop_index(
        "ix_knowledge_documents_status",
        table_name="knowledge_documents",
    )
    op.drop_index(
        "ix_knowledge_documents_knowledge_base_id",
        table_name="knowledge_documents",
    )
    op.drop_index(
        "ix_knowledge_documents_agent_id",
        table_name="knowledge_documents",
    )
    op.drop_table("knowledge_documents")
    op.drop_index("ix_knowledge_bases_status", table_name="knowledge_bases")
    op.drop_index("ix_knowledge_bases_agent_id", table_name="knowledge_bases")
    op.drop_table("knowledge_bases")
