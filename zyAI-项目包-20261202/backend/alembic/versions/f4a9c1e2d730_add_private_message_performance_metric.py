"""add private message performance metric

Revision ID: f4a9c1e2d730
Revises: e7c4b2a91f60
Create Date: 2026-09-02 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "f4a9c1e2d730"
down_revision: Union[str, None] = "e7c4b2a91f60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("topic_performances") as batch_op:
        batch_op.drop_constraint(
            "ck_topic_performance_non_negative",
            type_="check",
        )
        batch_op.add_column(
            sa.Column(
                "private_message_count",
                sa.BigInteger(),
                server_default="0",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "qualified",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )
        batch_op.drop_column("formula_version")
        batch_op.create_check_constraint(
            "ck_topic_performance_non_negative",
            "view_count >= 0 AND share_count >= 0 AND like_count >= 0 "
            "AND comment_count >= 0 AND private_message_count >= 0 AND score_x10 >= 0",
        )
    op.execute(
        sa.text(
            "UPDATE topic_performances "
            "SET qualified = CASE WHEN score_x10 > 500000 THEN TRUE ELSE FALSE END"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("topic_performances") as batch_op:
        batch_op.drop_constraint(
            "ck_topic_performance_non_negative",
            type_="check",
        )
        batch_op.drop_column("qualified")
        batch_op.drop_column("private_message_count")
        batch_op.add_column(
            sa.Column(
                "formula_version",
                sa.Integer(),
                server_default="1",
                nullable=False,
            )
        )
        batch_op.create_check_constraint(
            "ck_topic_performance_non_negative",
            "view_count >= 0 AND share_count >= 0 AND like_count >= 0 "
            "AND comment_count >= 0 AND score_x10 >= 0",
        )
