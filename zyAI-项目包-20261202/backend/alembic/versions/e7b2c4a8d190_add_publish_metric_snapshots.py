"""add publish_metric_snapshots table with backfill from metrics_json

Revision ID: e7b2c4a8d190
Revises: d2f6a8c1b470
Create Date: 2026-12-08 12:00:00
"""

import json
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7b2c4a8d190"
down_revision: Union[str, None] = "d2f6a8c1b470"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

METRIC_KEYS = ("views", "likes", "comments", "shares")


def _metric_int(metrics: dict, name: str) -> int:
    value = metrics.get(name, 0)
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float, str)) and str(value).isdigit():
        return int(value)
    return 0


def _parse_captured_at(metrics: dict, published_at, created_at):
    raw = metrics.get("last_synced_at")
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            pass
    return published_at or created_at


def upgrade() -> None:
    op.create_table(
        "publish_metric_snapshots",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("publish_record_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("views", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("likes", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("comments", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("shares", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("source", sa.String(length=10), server_default="sync", nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "views >= 0 AND likes >= 0 AND comments >= 0 AND shares >= 0",
            name="ck_metric_snapshot_non_negative",
        ),
        sa.ForeignKeyConstraint(
            ["publish_record_id"], ["publish_records.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_metric_snapshots_publish_record_id",
        "publish_metric_snapshots",
        ["publish_record_id"],
    )
    op.create_index(
        "ix_metric_snapshots_agent_id", "publish_metric_snapshots", ["agent_id"]
    )
    op.create_index(
        "ix_metric_snapshots_record_captured",
        "publish_metric_snapshots",
        ["publish_record_id", "captured_at"],
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, agent_id, platform, metrics_json, published_at, created_at "
            "FROM publish_records"
        )
    ).mappings()
    insert = sa.text(
        "INSERT INTO publish_metric_snapshots "
        "(publish_record_id, agent_id, platform, views, likes, comments, shares, "
        "source, captured_at, created_at) "
        "VALUES (:record_id, :agent_id, :platform, :views, :likes, :comments, :shares, "
        "'backfill', :captured_at, :created_at)"
    )
    now = datetime.now(timezone.utc).isoformat(sep=" ")
    for row in rows:
        raw = row["metrics_json"]
        if isinstance(raw, (str, bytes)):
            try:
                raw = json.loads(raw)
            except (ValueError, TypeError):
                continue
        if not isinstance(raw, dict):
            continue
        if not any(key in raw for key in METRIC_KEYS):
            continue
        captured_at = _parse_captured_at(raw, row["published_at"], row["created_at"])
        if captured_at is None:
            continue
        if isinstance(captured_at, datetime):
            # text() 参数按方言透传：统一成 ISO 字符串，SQLite/PG 两侧都能直接落列
            captured_at = captured_at.isoformat(sep=" ")
        bind.execute(
            insert,
            {
                "record_id": row["id"],
                "agent_id": row["agent_id"],
                "platform": row["platform"],
                "views": _metric_int(raw, "views"),
                "likes": _metric_int(raw, "likes"),
                "comments": _metric_int(raw, "comments"),
                "shares": _metric_int(raw, "shares"),
                "captured_at": captured_at,
                "created_at": now,
            },
        )


def downgrade() -> None:
    op.drop_index(
        "ix_metric_snapshots_record_captured", table_name="publish_metric_snapshots"
    )
    op.drop_index("ix_metric_snapshots_agent_id", table_name="publish_metric_snapshots")
    op.drop_index(
        "ix_metric_snapshots_publish_record_id", table_name="publish_metric_snapshots"
    )
    op.drop_table("publish_metric_snapshots")
