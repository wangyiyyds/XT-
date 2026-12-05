"""add system parameters

Revision ID: e31f4a7c902d
Revises: d95f713ab204
"""
from typing import Sequence, Union
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision: str = "e31f4a7c902d"
down_revision: Union[str, None] = "d95f713ab204"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


DEFAULT_SYS_PROMPT = """你是专业的短视频文案编剧。
根据用户选题和指令创作适合短视频平台的内容。
当用户要求生成视频方案时，仅输出结构化 JSON，字段必须包含：
title、total_duration、target_platform、scenes、bgm_suggestion、hashtags。
target_platform 只能使用内部代码 douyin、kuaishou 或 wechat。
每个 scene 必须包含 index、duration、narration、visual_description、text_overlay。
旁白要口语化；画面描述要具体；字幕每条尽量不超过 15 个汉字；
分镜时长合计与总时长误差不得超过 5 秒。
不要编造新闻事实、客户案例、平台资质或未经用户提供的数据。"""


def upgrade() -> None:
    system_parameters = op.create_table(
        "system_parameters",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column(
            "updated_by_agent_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["updated_by_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key"),
    )
    op.bulk_insert(
        system_parameters,
        [
            {
                "key": "sys_prompt",
                "value": DEFAULT_SYS_PROMPT,
                "description": "生成选题、文案和视频方案时使用的全局系统提示词。",
                "updated_by_agent_id": None,
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("system_parameters")
