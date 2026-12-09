"""聊天定稿 → 数字人视频（创作台第三步）。

定稿触发两种方式：成片按钮带 intent=confirm/regen 显式声明；或在聊天里说
"这版可以/发吧/出片"等口语（整句短消息才命中，带修改诉求的句子放行给模型）。
命中后把会话最新一版口播包装成结构化脚本（留档内容库）→ 确认态 →
自动创建火山数字人任务。
护栏：功能开关/凭证/单价齐备才劫持意图；每会话仅自动生成一次（失败不算）；
预算闸门由 AVATAR_MAX_NARRATION_CHARS 控制（0=关闭，超限需"确认超预算生成"放行）。
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Conversation, Script, VideoTask
from app.services.generation_model_settings import get_generation_model
from app.services.llm import get_llm_provider
from app.services.video_quotes import create_video_quote
from app.tasks.dispatch import dispatch_video

# 允许句首句尾的标点/表情/空白装饰（"这版可以👍" 也算），但句中再带任何其他汉字
# 即不匹配——"这版可以，标题再改改" 必须放行给正常聊天，绝不可劫持
_DECOR = r"[^一-鿿A-Za-z0-9]*"
CONFIRM_RE = re.compile(
    rf"^{_DECOR}(好了|好啦|行了|行吧|行|ok|okay|可以的|可以了|没问题|就这样|就这样吧"
    rf"|就它了|就这条|就这个|就这版|这版可以|这版就行|这版挺好|这版不错|这版满意"
    rf"|这个可以|这条可以|差不多了|满意了|满意|定了|搞定|发吧|出片|出视频|做视频"
    rf"|生成视频|生成数字人|直接生成|开始生成|生成吧|定稿|确认){_DECOR}$",
    re.I,
)
OVER_BUDGET_RE = re.compile(rf"^{_DECOR}(确认超预算生成|超预算生成){_DECOR}$")
REGEN_RE = re.compile(
    rf"^{_DECOR}(重新生成视频|重新生成一条|重新出片|重新生成|再来一条|再出一条|再来一个|再生成一条|再生成一次){_DECOR}$",
    re.I,
)

# 中文口播语速约 4 字/秒
_CHARS_PER_SECOND = 4


def is_feature_live() -> bool:
    """自动定稿生成是否可用：开关 + 凭证 + 单价（与 avatar_auto 同闸）。"""
    return bool(
        settings.volc_avatar_auto
        and settings.volc_avatar_configured
        and settings.volc_avatar_cny_per_second is not None
    )


def match_confirm_intent(
    message: str,
    generation_type: str | None,
    intent: str | None = None,
) -> str | None:
    if generation_type not in (None, "chat"):
        return None
    if not is_feature_live():
        return None
    # UI 按钮带显式 intent：免词法匹配直接命中
    if intent in ("confirm", "over_budget", "regen"):
        return intent
    text = (message or "").strip()
    for kind, pattern in (("confirm", CONFIRM_RE), ("over_budget", OVER_BUDGET_RE), ("regen", REGEN_RE)):
        if pattern.match(text):
            return kind
    return None


def plain_text(text: str) -> str:
    """剥离 markdown 标记，得到真正会进 TTS 的口播文本。"""
    cleaned = re.sub(r"^\s*(#+|[*\-\->+]+)\s*", "", text, flags=re.M)
    cleaned = re.sub(r"[*`#>|_~-]+", "", cleaned)
    return cleaned.strip()


def latest_narration(conversation: Conversation) -> str:
    for item in reversed(list(conversation.messages_json or [])):
        if str(item.get("role") or "") != "assistant":
            continue
        # 跳过定稿流程的控制类回复（提示/进度/成片），只认真正的口播稿。
        # 注意：超预算提示（video_reply）为规避前端"生成中"卡片不标 kind=video，
        # 但它同样带 video_event 字段且包含包装话术，必须一并跳过，
        # 否则"好了"会把包装话术当口播稿再走一轮精简，陷入死循环。
        if item.get("kind") == "video" or item.get("video_event"):
            continue
        content = str(item.get("content") or "").strip()
        if content:
            return content
    return ""


def estimate_from_text(text: str) -> tuple[int, int, float]:
    """返回 (口播字数, 预计秒数, 预计元)。剥掉 markdown 符号与空白。"""
    chars = len(re.findall(r"[一-鿿A-Za-z0-9]", plain_text(text)))
    seconds = max(5, math.ceil(chars / _CHARS_PER_SECOND))
    cost = round(seconds * float(settings.volc_avatar_cny_per_second or 0), 2)
    return chars, seconds, cost


async def _existing_task(db: AsyncSession, conversation: Conversation) -> VideoTask | None:
    return await db.scalar(
        select(VideoTask)
        .join(Script, Script.id == VideoTask.script_id)
        .where(Script.conversation_id == conversation.id)
        .order_by(VideoTask.id.desc())
        .limit(1)
    )


async def build_script_and_task(
    db: AsyncSession, conversation: Conversation, agent_id: int, topic_id: int,
    topic_title: str, narration: str, seconds: int
) -> VideoTask:
    total_duration = max(15, min(180, seconds))
    plan = {
        "title": (topic_title or "聊天定稿文案")[:200],
        "total_duration": total_duration,
        "target_platform": "douyin",
        "scenes": [
            {
                "index": 1,
                "duration": total_duration,
                "narration": narration[:3000],
                "visual_description": "数字人口播",
                "text_overlay": "",
            }
        ],
        "bgm_suggestion": "无",
        "hashtags": [],
    }
    version = (
        await db.scalar(select(func.max(Script.version)).where(Script.conversation_id == conversation.id))
        or 0
    ) + 1
    script = Script(
        topic_id=topic_id,
        conversation_id=conversation.id,
        agent_id=agent_id,
        title=plan["title"],
        content_json=plan,
        total_duration=total_duration,
        version=version,
        status="confirmed",
    )
    db.add(script)
    await db.flush()
    quote = create_video_quote(
        agent_id=agent_id,
        provider="volc_avatar",
        model=settings.volc_avatar_req_key,
        aspect_ratio="9:16",
        duration=total_duration,
    )
    task = VideoTask(
        script_id=script.id,
        agent_id=agent_id,
        settings_json={
            "voice_type": settings.digital_human_voice_type or "female_warm",
            "video_provider": "volc_avatar",
            "provider_model": settings.volc_avatar_req_key,
            "aspect_ratio": "9:16",
            "duration": total_duration,
            "paid_confirmed": True,
            "auto": True,
            "trigger": "chat_confirm",
            "quote_id": quote.get("quote_id"),
            "quoted_amount_minor": quote.get("amount_minor"),
            "quote_currency": quote.get("currency"),
            "provider_state": "prepared",
        },
    )
    db.add(task)
    return task


async def _auto_shorten(db: AsyncSession, topic_title: str, narration: str, limit: int) -> str:
    """超预算时调用大模型自动精简一版；失败返回空串（回退到提示人工精简）。"""
    try:
        selected_provider, selected_model, selected_api_key = await get_generation_model(db)
        provider = get_llm_provider(selected_model, selected_provider, selected_api_key, "")
        instruction = (
            f"把下面的数字人口播文案压缩到{limit}字以内：保持原意与风格，保留开头一句钩子和结尾行动指令，"
            "去掉标题行，不要任何解释或引号，只输出压缩后的口播正文。\n\n"
            f"{narration}"
        )
        parts: list[str] = []
        total = 0
        async for chunk in provider.stream_chat(topic_title, instruction, [], "", ""):
            parts.append(chunk)
            total += len(chunk)
            if total > 3000:
                break
        return "".join(parts).strip()
    except Exception:
        return ""


async def handle_avatar_confirm(
    db: AsyncSession,
    *,
    topic_id: int,
    topic_title: str,
    agent_id: int,
    conversation: Conversation,
    message: str,
    generation_type: str | None,
    intent: str | None = None,
) -> list[dict[str, Any]] | None:
    """命中定稿意图返回要下发的 SSE 事件列表；未命中返回 None（走正常生成）。"""
    kind = match_confirm_intent(message, generation_type, intent)
    if kind is None:
        return None
    narration = latest_narration(conversation)
    if not narration:
        return [
            {
                "type": "video_reply",
                "content": "还没有生成文案呢——先让 AI 写一版，改满意了再说「好了」。",
            }
        ]
    existing = await _existing_task(db, conversation)
    if existing is not None and existing.status in ("pending", "processing"):
        return [
            {
                "type": "video_progress",
                "task_id": existing.id,
                "status": existing.status,
                "progress": existing.progress,
                "content": "数字人视频正在生成中，稍等片刻…",
            }
        ]
    if existing is not None and existing.status == "completed" and kind != "regen":
        return [
            {
                "type": "video_done",
                "task_id": existing.id,
                "video_url": existing.video_url,
                "thumbnail_url": existing.thumbnail_url,
                "content": "本条会话已经生成过数字人视频（视频不满意可继续改文案后说「重新生成视频」）。",
            }
        ]
    chars, seconds, cost = estimate_from_text(narration)
    limit = settings.avatar_max_narration_chars
    # limit=0 → 预算闸门整体关闭：任何长度都直接出片，费用按实际时长计
    if limit > 0 and chars > limit and kind != "over_budget":
        draft = await _auto_shorten(db, topic_title, narration, limit)
        if draft:
            d_chars, d_seconds, d_cost = estimate_from_text(draft)
            # 精简稿作为普通稿件消息落库，下一轮"好了"/超预算放行取到的是它而不是长篇回复
            conversation.messages_json = [
                *list(conversation.messages_json or []),
                {
                    "role": "assistant",
                    "content": draft,
                    "generation_type": "chat",
                    "auto_shortened": True,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
            ]
            await db.commit()
            if d_chars <= limit:
                return [
                    {
                        "type": "video_reply",
                        "content": (
                            f"原口播约 {chars} 字（≈{cost:.1f} 元）超出 {limit} 字预算，已自动精简为：\n\n"
                            f"{draft}\n\n"
                            f"（约 {d_chars} 字 ≈ {d_seconds} 秒 ≈ {d_cost:.1f} 元）"
                            "满意就回复「好了」生成视频；想再调整，直接说修改要求。"
                        ),
                    }
                ]
            return [
                {
                    "type": "video_reply",
                    "content": (
                        f"已自动精简到约 {d_chars} 字，仍超出上限 {limit} 字"
                        f"（这版 ≈{d_seconds} 秒、约 {d_cost:.1f} 元）。"
                        "可以继续让我精简；回复「确认超预算生成」按这版精简稿直接出片。"
                    ),
                }
            ]
        return [
            {
                "type": "video_reply",
                "content": (
                    f"当前口播约 {chars} 字（预计 {seconds} 秒 ≈ {cost:.1f} 元），"
                    f"超出数字人预算上限 {settings.avatar_max_narration_chars} 字。"
                    "可以继续让我精简文案；确实要生成请回复「确认超预算生成」。"
                ),
            }
        ]
    task = await build_script_and_task(
            db, conversation, agent_id, topic_id, topic_title, narration, seconds
        )
    await db.commit()
    await db.refresh(task)
    task.celery_task_id = dispatch_video(task.id)
    await db.commit()
    return [
        {
            "type": "video_started",
            "task_id": task.id,
            "estimated_seconds": seconds,
            "estimated_cost_yuan": cost,
            "content": (
                f"🎬 数字人视频开始生成（约 {seconds} 秒 · 预计 {cost:.1f} 元），"
                "通常需要 2~4 分钟，进度会显示在这里。"
            ),
        }
    ]
