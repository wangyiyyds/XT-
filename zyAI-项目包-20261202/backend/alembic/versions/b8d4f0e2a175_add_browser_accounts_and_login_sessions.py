"""add browser account columns, browser_login_sessions table, publish_records.browser_json

Revision ID: b8d4f0e2a175
Revises: e7b2c4a8d190
Create Date: 2026-12-09 10:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b8d4f0e2a175"
down_revision: Union[str, None] = "e7b2c4a8d190"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "social_accounts",
        sa.Column("auth_mode", sa.String(length=20), server_default="oauth", nullable=False),
    )
    op.add_column(
        "social_accounts",
        sa.Column("login_status", sa.String(length=20), server_default="unknown", nullable=False),
    )
    op.add_column(
        "social_accounts",
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_social_accounts_auth_mode", "social_accounts", ["auth_mode"]
    )
    op.add_column(
        "publish_records",
        sa.Column(
            "browser_json",
            sa.JSON().with_variant(postgresql_jsonb := sa.dialects.postgresql.JSONB(), "postgresql"),
            server_default=sa.text("('{}')"),
            nullable=False,
        ),
    )

    op.create_table(
        "browser_login_sessions",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("social_account_id", PK_TYPE, nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=16), server_default="login", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="waiting_scan", nullable=False),
        sa.Column("qr_path", sa.String(length=500), nullable=True),
        sa.Column(
            "result_json",
            sa.JSON().with_variant(postgresql_jsonb, "postgresql"),
            server_default=sa.text("('{}')"),
            nullable=False,
        ),
        sa.Column("error_msg", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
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
            ["social_account_id"], ["social_accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_browser_login_sessions_agent_id", "browser_login_sessions", ["agent_id"]
    )
    op.create_index(
        "ix_browser_login_sessions_status", "browser_login_sessions", ["status"]
    )
    op.create_index(
        "ix_browser_login_sessions_account_status",
        "browser_login_sessions",
        ["social_account_id", "status"],
    )

    # 老的手动交接微信账号（scope='manual_publish'）语义归入 auth_mode='manual'
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE social_accounts SET auth_mode = 'manual' "
            "WHERE scope = 'manual_publish'"
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_browser_login_sessions_account_status", table_name="browser_login_sessions"
    )
    op.drop_index("ix_browser_login_sessions_status", table_name="browser_login_sessions")
    op.drop_index("ix_browser_login_sessions_agent_id", table_name="browser_login_sessions")
    op.drop_table("browser_login_sessions")
    op.drop_column("publish_records", "browser_json")
    op.drop_index("ix_social_accounts_auth_mode", table_name="social_accounts")
    op.drop_column("social_accounts", "last_login_at")
    op.drop_column("social_accounts", "login_status")
    op.drop_column("social_accounts", "auth_mode")
