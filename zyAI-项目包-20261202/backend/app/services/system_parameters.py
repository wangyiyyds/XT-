import json
from copy import deepcopy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SystemParameter


DEFAULT_SYS_PROMPT = """你是专业的短视频文案编剧。
根据用户选题和指令创作适合短视频平台的内容。
当用户要求生成视频方案时，仅输出结构化 JSON，字段必须包含：
title、total_duration、target_platform、scenes、bgm_suggestion、hashtags。
target_platform 只能使用内部代码 douyin、kuaishou 或 wechat。
每个 scene 必须包含 index、duration、narration、visual_description、text_overlay。
旁白要口语化；画面描述要具体；字幕每条尽量不超过 15 个汉字；
分镜时长合计与总时长误差不得超过 5 秒。
不要编造新闻事实、客户案例、平台资质或未经用户提供的数据。"""

SYSTEM_PARAMETER_DEFINITIONS = {
    "sys_prompt": {
        "value": DEFAULT_SYS_PROMPT,
        "description": "生成选题、文案和视频方案时使用的全局系统提示词。",
    }
}

PERFORMANCE_FORMULA_PARAMETER_KEY = "topic_performance_formula"
PERFORMANCE_WEIGHT_MODE = "independent"
DEFAULT_TOTAL_SCORE_THRESHOLD = 50_000
DEFAULT_PERFORMANCE_FORMULA: dict[str, Any] = {
    "weights": {
        "view": 100,
        "share": 100,
        "like": 100,
        "comment": 100,
        "private_message": 100,
    },
    "thresholds": {
        "view": 10_000,
        "share": 100,
        "like": 100,
        "comment": 80,
        "private_message": 5,
    },
    "total_score_threshold": DEFAULT_TOTAL_SCORE_THRESHOLD,
    "auto_import_enabled": True,
}


def _valid_performance_formula(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    weights = value.get("weights")
    thresholds = value.get("thresholds")
    metric_keys = {"view", "share", "like", "comment", "private_message"}
    if not isinstance(weights, dict) or not isinstance(thresholds, dict):
        return False
    if set(weights) != metric_keys or set(thresholds) != metric_keys:
        return False
    if any(
        not isinstance(item, int)
        or isinstance(item, bool)
        or item < 0
        or item > 1_000
        for item in weights.values()
    ):
        return False
    if any(
        not isinstance(item, int)
        or isinstance(item, bool)
        or item < 0
        or item > 10_000_000_000
        for item in thresholds.values()
    ):
        return False
    total_score_threshold = value.get(
        "total_score_threshold",
        DEFAULT_TOTAL_SCORE_THRESHOLD,
    )
    if (
        not isinstance(total_score_threshold, int)
        or isinstance(total_score_threshold, bool)
        or total_score_threshold < 0
        or total_score_threshold > 10_000_000_000
    ):
        return False
    return isinstance(value.get("auto_import_enabled"), bool)


async def get_performance_formula(db: AsyncSession) -> dict[str, Any]:
    raw_value = await db.scalar(
        select(SystemParameter.value).where(
            SystemParameter.key == PERFORMANCE_FORMULA_PARAMETER_KEY
        )
    )
    if raw_value:
        try:
            parsed = json.loads(raw_value)
        except (TypeError, ValueError, json.JSONDecodeError):
            parsed = None
        if _valid_performance_formula(parsed):
            weights = dict(parsed["weights"])
            if parsed.get("weight_mode") != PERFORMANCE_WEIGHT_MODE:
                weights = {key: 100 for key in weights}
            return {
                "weights": weights,
                "thresholds": dict(parsed["thresholds"]),
                "total_score_threshold": parsed.get(
                    "total_score_threshold",
                    DEFAULT_TOTAL_SCORE_THRESHOLD,
                ),
                "auto_import_enabled": parsed["auto_import_enabled"],
            }
    return deepcopy(DEFAULT_PERFORMANCE_FORMULA)


async def save_performance_formula(
    db: AsyncSession,
    *,
    weights: dict[str, int],
    thresholds: dict[str, int],
    total_score_threshold: int,
    auto_import_enabled: bool,
    updated_by_agent_id: int,
) -> dict[str, Any]:
    configured = {
        "weights": dict(weights),
        "thresholds": dict(thresholds),
        "total_score_threshold": total_score_threshold,
        "auto_import_enabled": auto_import_enabled,
    }
    parameter = await db.get(SystemParameter, PERFORMANCE_FORMULA_PARAMETER_KEY)
    stored_config = {**configured, "weight_mode": PERFORMANCE_WEIGHT_MODE}
    serialized = json.dumps(stored_config, ensure_ascii=False, separators=(",", ":"))
    if parameter is None:
        parameter = SystemParameter(
            key=PERFORMANCE_FORMULA_PARAMETER_KEY,
            value=serialized,
            description="内容表现五项指标、加权总分门槛和自动入库开关。",
        )
        db.add(parameter)
    else:
        parameter.value = serialized
    parameter.updated_by_agent_id = updated_by_agent_id
    await db.commit()
    return configured


async def list_system_parameters(db: AsyncSession) -> list[SystemParameter]:
    stored = {
        item.key: item
        for item in (await db.scalars(select(SystemParameter).order_by(SystemParameter.key))).all()
    }
    return [
        stored.get(key)
        or SystemParameter(
            key=key,
            value=definition["value"],
            description=definition["description"],
        )
        for key, definition in SYSTEM_PARAMETER_DEFINITIONS.items()
    ]


async def get_system_prompt(db: AsyncSession) -> str:
    value = await db.scalar(
        select(SystemParameter.value).where(SystemParameter.key == "sys_prompt")
    )
    return value.strip() if value and value.strip() else DEFAULT_SYS_PROMPT
