"""add topic performance tracking

Revision ID: e7c4b2a91f60
Revises: d4b7a1e9c263
Create Date: 2026-09-01 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e7c4b2a91f60"
down_revision: Union[str, None] = "d4b7a1e9c263"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None
ID_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "topic_performances",
        sa.Column("id", ID_TYPE, autoincrement=True, nullable=False),
        sa.Column("topic_id", ID_TYPE, nullable=False),
        sa.Column("agent_id", ID_TYPE, nullable=False),
        sa.Column("conversation_id", ID_TYPE, nullable=True),
        sa.Column("message_index", sa.Integer(), nullable=False),
        sa.Column("copy_snapshot", sa.Text(), nullable=False),
        sa.Column("view_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("share_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("like_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("comment_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("score_x10", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("formula_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "knowledge_status",
            sa.String(length=30),
            server_default="not_qualified",
            nullable=False,
        ),
        sa.Column("knowledge_base_id", ID_TYPE, nullable=True),
        sa.Column("knowledge_document_id", ID_TYPE, nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "view_count >= 0 AND share_count >= 0 AND like_count >= 0 "
            "AND comment_count >= 0 AND score_x10 >= 0",
            name="ck_topic_performance_non_negative",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"], ["knowledge_bases.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_document_id"], ["knowledge_documents.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("knowledge_document_id"),
        sa.UniqueConstraint("topic_id", name="uq_topic_performance_topic"),
    )
    op.create_index(
        "ix_topic_performances_agent_id", "topic_performances", ["agent_id"]
    )
    op.create_index(
        "ix_topic_performances_conversation_id", "topic_performances", ["conversation_id"]
    )
    op.create_index(
        "ix_topic_performances_knowledge_base_id", "topic_performances", ["knowledge_base_id"]
    )
    op.create_index(
        "ix_topic_performances_knowledge_status", "topic_performances", ["knowledge_status"]
    )
    op.create_index(
        "ix_topic_performances_topic_id", "topic_performances", ["topic_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_topic_performances_topic_id", table_name="topic_performances")
    op.drop_index("ix_topic_performances_knowledge_status", table_name="topic_performances")
    op.drop_index("ix_topic_performances_knowledge_base_id", table_name="topic_performances")
    op.drop_index("ix_topic_performances_conversation_id", table_name="topic_performances")
    op.drop_index("ix_topic_performances_agent_id", table_name="topic_performances")
    op.drop_table("topic_performances")
