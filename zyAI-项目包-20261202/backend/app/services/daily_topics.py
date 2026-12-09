"""每日推荐选题：按星期固定视频类型，结合知识库与大模型每天为各用户生成不重复选题。

矩阵来源：先霆教育·短直联动内容矩阵（短直联动，每周轮换选题，内容结构持续循环）。
"""
from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, distinct, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (
    Agent,
    Conversation,
    DailyTopicClaim,
    KnowledgeBase,
    PublishRecord,
    Script,
    Topic,
    UsageLog,
    VideoTask,
    utc_now,
)
from app.services.generation_model_settings import get_generation_model
from app.services.knowledge import retrieve_knowledge
from app.services.llm import get_llm_provider
from app.services.system_parameters import get_system_prompt
from app.services.video_materials import resolve_material_kb_ids


logger = logging.getLogger(__name__)

SHANGHAI = ZoneInfo("Asia/Shanghai")
DAILY_SOURCE = "daily"
# 占位锁超过该时长仍未出结果（进程被杀等），视为失效，可被重新抢占
CLAIM_STALE_SECONDS = 10 * 60


@dataclass(frozen=True)
class DailyVideoType:
    weekday: int  # 0=周一 … 6=周日
    name: str
    goal: str
    # 该类型的叙事规范：出题与写文案时一并注入，保证成稿符合当日类型
    narrative: str = ""


DAILY_MATRIX: dict[int, DailyVideoType] = {
    item.weekday: item
    for item in (
        DailyVideoType(
            0,
            "痛点型短视频",
            "让客户发现问题",
            "开头用学生/家长正在经历的具体场景钩住观众，指出他们习以为常却被忽略的困扰；"
            "中段展开这个痛点持续下去的现实代价，语气共情如朋友提醒，不贩卖焦虑、不夸大后果；"
            "结尾给出解决方向但不急于推销，引导评论或私信说出自己的情况。",
        ),
        DailyVideoType(
            1,
            "认知型短视频",
            "让客户改变观念",
            "开头抛出一个反常识观点或普遍误区；中段用逻辑与可验证的事实拆解为什么旧观念不再成立；"
            "给出一个新的判断框架让观众替换原有认知；落点在引发讨论与关注，自信但不尖锐，不贬低持有旧观念的观众。",
        ),
        DailyVideoType(
            2,
            "趋势型短视频",
            "让客户看到机会",
            "开头从近期可感知的变化切入（就业环境、行业转向、政策方向）；"
            "中段回答『这跟我家孩子有什么关系』，说明机会窗口为什么现在打开；"
            "结尾给出提前布局的行动建议，引导收藏与转发；趋势表述以常识和知识库已有内容为准，不虚构具体数据。",
        ),
        DailyVideoType(
            3,
            "案例型短视频",
            "让客户相信结果",
            "开头用一句结果反差或真实感强的学生故事引入（可匿名化处理）；"
            "中段讲清转变过程中的关键节点以及方法在其中起的作用，突出『普通人可复制』的路径而非天赋；"
            "结尾引导观众私信说明自己孩子的情况以获取参照建议；不虚构具体录取院校、薪资数字。",
        ),
        DailyVideoType(
            4,
            "专业型短视频",
            "让客户认可校长",
            "以校长/老师第一人称开口，围绕一个家长最常问的专业问题展开；"
            "通过拆解一个典型问题的判断过程展示专业度，给出可带走的原则或清单；"
            "人设稳重可信，不吹头衔，专业表述须与知识库品牌信息一致；结尾引导预约咨询或进直播间。",
        ),
        DailyVideoType(
            5,
            "实力型短视频",
            "让客户信任学校",
            "开头用看得见的实物或场景建立第一印象（校园、实训、办学年限、合作资源）；"
            "中段用『你能亲眼验证』的视角逐项展示，少形容词多事实；"
            "结尾传递长期办学的底气，引导实地考察或观看直播；不夸大无法验证的承诺。",
        ),
        DailyVideoType(
            6,
            "方案型短视频",
            "让客户产生行动",
            "开头直接点明这是一条能带走的行动路径（时间线/步骤清单）；"
            "中段把方案拆成观众明天就能做的低门槛动作，讲清每一步的目的；"
            "结尾给出明确的下一步行动指令（咨询、领取资料、看直播），可以用行动理由促动，但不得虚构限时限量 scarcity。",
        ),
    )
}


def spec_for_video_type(video_type: str) -> DailyVideoType | None:
    """按类型名反查当日类型规范（选题记录只存了 name，文案链路据此找回 goal 与 narrative）。"""
    if not video_type:
        return None
    for item in DAILY_MATRIX.values():
        if item.name == video_type:
            return item
    return None


def shanghai_today() -> date:
    return datetime.now(SHANGHAI).date()


def normalize_topic_key(title: str) -> str:
    cleaned = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", str(title or "")).casefold())
    if not cleaned:
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


async def recent_daily_exclusions(
    db: AsyncSession,
    *,
    agent_id: int,
    task_date: date,
    days: int | None = None,
) -> list[str]:
    window = (days or settings.daily_topics_dedup_days)
    start = task_date - timedelta(days=window - 1)
    rows = (
        await db.scalars(
            select(Topic.title).where(
                Topic.agent_id == agent_id,
                Topic.source == DAILY_SOURCE,
                Topic.task_date >= start,
                Topic.task_date <= task_date,
            )
        )
    ).all()
    return [str(title) for title in rows if str(title or "").strip()]


def dedupe_candidates(
    candidates: list[dict[str, str]],
    exclude_keys: set[str],
) -> tuple[list[dict[str, str]], int]:
    """按归一化指纹过滤：与历史及批内先到者重复的丢弃。返回 (保留项, 丢弃数)。"""
    kept: list[dict[str, str]] = []
    seen = set(exclude_keys)
    dropped = 0
    for item in candidates:
        title = str(item.get("title") or "").strip()[:200]
        if not title:
            dropped += 1
            continue
        key = normalize_topic_key(title)
        if key and key in seen:
            dropped += 1
            continue
        seen.add(key)
        kept.append({"title": title, "angle": str(item.get("angle") or "").strip()[:500]})
    return kept, dropped


def _role_aware_context(agent: Agent, knowledge_context: str) -> str:
    role = (
        "[当前创作角色｜必须贯穿本次输出]\n"
        f"角色名称：{agent.role_title}\n"
        f"角色说明：{agent.role_description}\n"
        "输出必须符合该角色的专业背景、观察视角、措辞习惯和受众价值；"
        "不得声称角色说明之外未经证实的个人经历。"
    )
    return f"{role}\n\n[可引用知识]\n{knowledge_context}" if knowledge_context else role


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def _acquire_claim(db: AsyncSession, agent_id: int, task_date: date, *, force: bool) -> DailyTopicClaim | None:
    """抢占当日生成资格；返回 None 表示今天已生成过或另有任务正在进行。"""
    claim = await db.scalar(
        select(DailyTopicClaim).where(
            DailyTopicClaim.agent_id == agent_id,
            DailyTopicClaim.task_date == task_date,
        )
    )
    if claim is not None:
        in_progress = (
            claim.topic_count == 0
            and (utc_now() - _as_utc(claim.created_at)) < timedelta(seconds=CLAIM_STALE_SECONDS)
        )
        if not force and (claim.topic_count > 0 or in_progress):
            return None
        await db.delete(claim)
        await db.flush()
    claim = DailyTopicClaim(agent_id=agent_id, task_date=task_date, topic_count=0)
    db.add(claim)
    try:
        await db.commit()
    except IntegrityError:  # 并发下另一进程已占位
        await db.rollback()
        return None
    return claim


async def _release_claim(db: AsyncSession, agent_id: int, task_date: date) -> None:
    await db.execute(
        delete(DailyTopicClaim).where(
            DailyTopicClaim.agent_id == agent_id,
            DailyTopicClaim.task_date == task_date,
        )
    )
    await db.commit()


async def generate_daily_topics_for_agent(
    db: AsyncSession,
    agent_id: int,
    *,
    task_date: date | None = None,
    force: bool = False,
) -> dict[str, object]:
    task_date = task_date or shanghai_today()
    spec = DAILY_MATRIX[task_date.weekday()]

    agent = await db.get(Agent, agent_id)
    if agent is None:
        return {"status": "failed", "agent_id": agent_id, "error": "agent_not_found"}

    existing = await db.scalar(
        select(Topic.id).where(
            Topic.agent_id == agent_id,
            Topic.source == DAILY_SOURCE,
            Topic.task_date == task_date,
        ).limit(1)
    )
    if existing is not None and not force:
        return {"status": "skipped", "agent_id": agent_id, "task_date": task_date.isoformat()}
    if force and existing is not None:
        # 只重建尚未开始创作的草稿，保护用户已进行的会话
        stale_ids = (
            await db.scalars(
                select(Topic.id).where(
                    Topic.agent_id == agent_id,
                    Topic.source == DAILY_SOURCE,
                    Topic.task_date == task_date,
                    Topic.status == "draft",
                )
            )
        ).all()
        if stale_ids:
            used_ids = set(
                (
                    await db.scalars(
                        select(Conversation.topic_id).where(Conversation.topic_id.in_(list(stale_ids)))
                    )
                ).all()
            )
            removable = [item for item in stale_ids if item not in used_ids]
            if removable:
                await db.execute(delete(Topic).where(Topic.id.in_(removable)))
        await db.commit()

    # 抢占当日占位锁：定时批与页面懒生成并发时只有一方真正出题
    claim = await _acquire_claim(db, agent_id, task_date, force=force)
    if claim is None:
        return {"status": "skipped", "agent_id": agent_id, "task_date": task_date.isoformat()}

    try:
        kb_ids = list(
            await db.scalars(
                select(KnowledgeBase.id).where(
                    KnowledgeBase.agent_id == agent_id,
                    KnowledgeBase.scope != "global",
                    KnowledgeBase.status == "active",
                ).limit(10)
            )
        )
        # 按当日视频类型路由素材库（System Prompt V3.0 第六/十七部分：该类型主要服务的素材库）；
        # 合并结果随下方 topics 写入 knowledge_base_ids_json 供溯源
        kb_ids = list(dict.fromkeys([*kb_ids, *await resolve_material_kb_ids(db, spec.name)]))
        knowledge = await retrieve_knowledge(
            db,
            agent_id=agent_id,
            knowledge_base_ids=kb_ids,
            query=f"{spec.name}：{spec.goal}",
        )
        selected_provider, selected_model, selected_api_key = await get_generation_model(db)
        system_prompt = await get_system_prompt(db)
        provider = get_llm_provider(
            selected_model,
            selected_provider,
            selected_api_key,
            system_prompt,
        )

        exclude_titles = await recent_daily_exclusions(db, agent_id=agent_id, task_date=task_date)
        count = settings.daily_topics_count
        context = _role_aware_context(agent, knowledge.context)
        candidates, dropped = await _collect_once(
            provider,
            spec=spec,
            context=context,
            exclude_titles=exclude_titles,
            task_date=task_date,
            count=count,
        )
        if len(candidates) < count:
            # 补一次换题调用：把已接收标题一并加入排除清单
            extra_excludes = [*exclude_titles, *[item["title"] for item in candidates]]
            more, more_dropped = await _collect_once(
                provider,
                spec=spec,
                context=context,
                exclude_titles=extra_excludes,
                task_date=task_date,
                count=count - len(candidates),
            )
            candidates.extend(more)
            dropped += more_dropped
        if len(candidates) < count:
            logger.warning(
                "daily_topics_below_count agent_id=%s task_date=%s got=%d want=%d",
                agent_id, task_date, len(candidates), count,
            )
        if not candidates:
            await _release_claim(db, agent_id, task_date)
            return {"status": "failed", "agent_id": agent_id, "error": "no_candidates_after_dedup"}

        usage = knowledge.usage if isinstance(knowledge.usage, dict) else {}
        for item in candidates:
            db.add(
                Topic(
                    agent_id=agent_id,
                    title=item["title"],
                    source=DAILY_SOURCE,
                    raw_input=f"{task_date.isoformat()} {spec.name}｜{spec.goal}",
                    status="draft",
                    candidates_json=[item],
                    knowledge_base_ids_json=kb_ids,
                    knowledge_usage_json=usage,
                    task_date=task_date,
                    video_type=spec.name,
                )
            )
        db.add(
            UsageLog(
                agent_id=agent_id,
                type="llm",
                detail={
                    "action": "daily_topic_generation",
                    "provider_mode": provider.mode,
                    "task_date": task_date.isoformat(),
                    "video_type": spec.name,
                    "candidate_count": len(candidates),
                    "dedup_dropped": dropped,
                    "knowledge_fragment_count": usage.get("used_fragment_count", 0),
                },
            )
        )
        claim.topic_count = len(candidates)
        await db.commit()
        return {
            "status": "generated",
            "agent_id": agent_id,
            "task_date": task_date.isoformat(),
            "count": len(candidates),
        }
    except Exception:
        await db.rollback()  # 清掉可能失败的尾事务，再把占位锁释放给下一次尝试
        await _release_claim(db, agent_id, task_date)
        raise


async def _collect_once(
    provider,
    *,
    spec: DailyVideoType,
    context: str,
    exclude_titles: list[str],
    task_date: date,
    count: int,
) -> tuple[list[dict[str, str]], int]:
    raw = await provider.suggest_daily_topics(
        video_type=spec.name,
        goal=spec.goal,
        narrative=spec.narrative,
        knowledge_context=context,
        exclude_titles=exclude_titles,
        seed=task_date.isoformat(),
        count=count,
    )
    base_keys = {normalize_topic_key(item) for item in exclude_titles} - {""}
    kept, dropped = dedupe_candidates(raw, base_keys)
    return kept[:count], dropped


async def generate_daily_topics_all(db: AsyncSession) -> dict[str, int]:
    if not settings.daily_topics_enabled:
        return {"disabled": 1}
    agents = (
        await db.scalars(
            select(Agent).where(
                Agent.status == "active",
                Agent.runtime_enabled.is_(True),
                Agent.persona_completed_at.is_not(None),
            )
        )
    ).all()
    limit = settings.daily_topics_max_agents
    if limit > 0:
        agents = agents[:limit]
    stats = {"generated": 0, "skipped": 0, "failed": 0}
    for agent in agents:
        try:
            result = await generate_daily_topics_for_agent(db, agent.id)
        except Exception:  # 单用户失败不影响其余
            logger.exception("daily_topics_agent_failed agent_id=%s", agent.id)
            stats["failed"] += 1
            continue
        status = str(result.get("status"))
        if status in stats:
            stats[status] += 1
        else:
            stats["failed"] += 1
    logger.info("daily_topics_run %s", stats)
    return stats


async def ensure_daily_topics_block(
    db: AsyncSession,
    *,
    agent_id: int,
    task_date: date | None = None,
) -> dict[str, object]:
    """读取当日推荐；若还没生成（beat 未跑到/没部署、用户晚于 07:00 注册、当日批量失败），
    就地懒生成一次。懒生成失败不阻断请求，返回未生成的空块由前端提示。"""
    task_date = task_date or shanghai_today()
    block = await load_daily_topics_block(db, agent_id=agent_id, task_date=task_date)
    if not block["generated"] and task_date == shanghai_today():
        # 只为"今天"补生成；回看历史日期保持只读
        try:
            await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)
            block = await load_daily_topics_block(db, agent_id=agent_id, task_date=task_date)
        except Exception:
            logger.exception("daily_topics_lazy_generation_failed agent_id=%s", agent_id)
    return block


async def load_daily_topics_block(
    db: AsyncSession,
    *,
    agent_id: int,
    task_date: date | None = None,
) -> dict[str, object]:
    task_date = task_date or shanghai_today()
    spec = DAILY_MATRIX[task_date.weekday()]
    rows = (
        await db.scalars(
            select(Topic)
            .where(
                Topic.agent_id == agent_id,
                Topic.source == DAILY_SOURCE,
                Topic.task_date == task_date,
            )
            .order_by(Topic.id)
        )
    ).all()
    # 已发布的选题：工作台据此置灰（文案→成片→发布记录任一链路 published 即算）
    published_ids = set(
        await db.scalars(
            select(distinct(Script.topic_id))
            .join(VideoTask, VideoTask.script_id == Script.id)
            .join(PublishRecord, PublishRecord.video_task_id == VideoTask.id)
            .where(
                PublishRecord.status == "published",
                Script.topic_id.in_([row.id for row in rows] or [-1]),
            )
        )
    )
    items = []
    for row in rows:
        angle = ""
        if row.candidates_json:
            first = row.candidates_json[0]
            if isinstance(first, dict):
                angle = str(first.get("angle") or "")
        items.append(
            {
                "topic_id": row.id,
                "title": row.title,
                "angle": angle,
                "status": row.status,
                "published": row.id in published_ids,
            }
        )
    return {
        "date": task_date.isoformat(),
        "weekday": task_date.weekday(),
        "video_type": spec.name,
        "goal": spec.goal,
        "generated": bool(items),
        "items": items,
    }
