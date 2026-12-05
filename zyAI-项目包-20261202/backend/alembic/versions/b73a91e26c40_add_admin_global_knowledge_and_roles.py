"""add admin global knowledge and agent roles

Revision ID: b73a91e26c40
Revises: 8f2c1a9d4b7e
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "b73a91e26c40"
down_revision: Union[str, None] = "8f2c1a9d4b7e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.add_column("agents", sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("agents", sa.Column("role_key", sa.String(50), server_default="custom", nullable=False))
    op.add_column("agents", sa.Column("role_title", sa.String(100), server_default="专业内容创作者", nullable=False))
    op.add_column("agents", sa.Column("role_description", sa.Text(), server_default="以专业、真实、对受众有帮助的方式进行内容创作。", nullable=False))
    op.create_index("ix_agents_is_admin", "agents", ["is_admin"])
    op.add_column("knowledge_bases", sa.Column("scope", sa.String(20), server_default="private", nullable=False))
    op.add_column("knowledge_bases", sa.Column("category", sa.String(30), server_default="general", nullable=False))
    op.add_column("knowledge_bases", sa.Column("is_default", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_index("ix_knowledge_bases_scope", "knowledge_bases", ["scope"])
    op.create_index("ix_knowledge_bases_category", "knowledge_bases", ["category"])
    op.create_index("ix_knowledge_bases_is_default", "knowledge_bases", ["is_default"])

def downgrade() -> None:
    op.drop_index("ix_knowledge_bases_is_default", table_name="knowledge_bases")
    op.drop_index("ix_knowledge_bases_category", table_name="knowledge_bases")
    op.drop_index("ix_knowledge_bases_scope", table_name="knowledge_bases")
    op.drop_column("knowledge_bases", "is_default")
    op.drop_column("knowledge_bases", "category")
    op.drop_column("knowledge_bases", "scope")
    op.drop_index("ix_agents_is_admin", table_name="agents")
    op.drop_column("agents", "role_description")
    op.drop_column("agents", "role_title")
    op.drop_column("agents", "role_key")
    op.drop_column("agents", "is_admin")
