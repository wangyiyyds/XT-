"""add encrypted model api keys

Revision ID: d95f713ab204
Revises: c84d2e71a901
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d95f713ab204"
down_revision: Union[str, None] = "c84d2e71a901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("generation_model_settings", sa.Column("qwen_api_key_encrypted", sa.Text(), nullable=True))
    op.add_column("generation_model_settings", sa.Column("deepseek_api_key_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("generation_model_settings", "deepseek_api_key_encrypted")
    op.drop_column("generation_model_settings", "qwen_api_key_encrypted")
