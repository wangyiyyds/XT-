"""add daily topic fields (task_date / video_type) to topics

Revision ID: b3e8a1c47d52
Revises: a1c5e7f93b20
Create Date: 2026-12-05 16:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b3e8a1c47d52"
down_revision: Union[str, None] = "a1c5e7f93b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("topics", sa.Column("task_date", sa.Date(), nullable=True))
    op.add_column("topics", sa.Column("video_type", sa.String(length=50), nullable=True))
    op.create_index("ix_topics_task_date", "topics", ["task_date"])


def downgrade() -> None:
    op.drop_index("ix_topics_task_date", table_name="topics")
    with op.batch_alter_table("topics") as batch_op:
        batch_op.drop_column("video_type")
        batch_op.drop_column("task_date")
