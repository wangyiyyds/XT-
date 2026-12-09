from fastapi import APIRouter
from sqlalchemy import func, or_, select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Conversation, PublishRecord, Script, Topic, VideoTask
from app.schemas import (
    AttentionTaskResponse,
    DailyTopicsResponse,
    RouteStageResponse,
    WorkspaceSummaryResponse,
)
from app.services.daily_topics import ensure_daily_topics_block, shanghai_today


router = APIRouter(prefix="/workspace", tags=["workspace"])


@router.get("/summary", response_model=WorkspaceSummaryResponse)
async def summary(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> WorkspaceSummaryResponse:
    # source="daily" 的系统推送本不参与"最近选题"语义，避免劫持用户自己的创作流程；
    # 但一旦"开工"（status != draft，用户进去创作过）就属于创作主线，要能显示成片/发布进度
    latest_topic = await db.scalar(
        select(Topic)
        .where(
            Topic.agent_id == current_agent.id,
            or_(Topic.source != "daily", Topic.status != "draft"),
        )
        .order_by(Topic.updated_at.desc())
        .limit(1)
    )
    # 打开工作台即保证今日推荐可用：beat 没跑/没部署/晚注册时在这里补生成
    daily_topics = DailyTopicsResponse(
        **await ensure_daily_topics_block(
            db,
            agent_id=current_agent.id,
            task_date=shanghai_today(),
        )
    )
    if latest_topic is None:
        return WorkspaceSummaryResponse(
            route_stages=[
                RouteStageResponse(key="topic", label="选题", state="current", status_text="待开始"),
                RouteStageResponse(key="script", label="文案", state="waiting", status_text="等待选题"),
            ],
            attention_tasks=[],
            latest_topic=None,
            is_first_use=True,
            daily_topics=daily_topics,
        )

    latest_conversation = await db.scalar(
        select(Conversation)
        .where(
            Conversation.topic_id == latest_topic.id,
            Conversation.agent_id == current_agent.id,
        )
        .order_by(Conversation.updated_at.desc())
        .limit(1)
    )
    latest_script = None
    if latest_conversation is not None:
        latest_script = await db.scalar(
            select(Script)
            .where(
                Script.conversation_id == latest_conversation.id,
                Script.agent_id == current_agent.id,
            )
            .order_by(Script.version.desc())
            .limit(1)
        )

    tasks: list[AttentionTaskResponse] = []
    if latest_script is None:
        script_state = "current"
        script_text = "继续生成"
        tasks.append(
            AttentionTaskResponse(
                id=f"topic-{latest_topic.id}",
                title=latest_topic.title,
                stage="文案",
                state="current",
                status_text="继续创作",
                route=f"/content/topics/{latest_topic.id}/chat",
            )
        )
    elif latest_script.status == "draft":
        script_state = "current"
        script_text = "等待确认"
        tasks.append(
            AttentionTaskResponse(
                id=f"script-{latest_script.id}",
                title=latest_script.title,
                stage="文案",
                state="waiting",
                status_text="确认或继续编辑",
                route=f"/content/scripts/{latest_script.id}/edit",
            )
        )
    else:
        script_state = "completed"
        script_text = "已确认"

    # 数字人→发布链路：发布完成后，今日待办对应位显示「已完成」
    video_state, video_text = "waiting", "等待文案确认"
    publish_state, publish_text = "waiting", "等待成片"
    if latest_script is not None and latest_script.status != "draft" and latest_conversation is not None:
        video_task = await db.scalar(
            select(VideoTask)
            .join(Script, Script.id == VideoTask.script_id)
            .where(Script.conversation_id == latest_conversation.id)
            .order_by(VideoTask.id.desc())
            .limit(1)
        )
        chat_route = f"/content/topics/{latest_topic.id}/chat"
        if video_task is None:
            video_state, video_text = "current", "去生成"
            tasks.append(
                AttentionTaskResponse(
                    id=f"video-{latest_script.id}",
                    title=latest_topic.title,
                    stage="数字人",
                    state="current",
                    status_text="文案已确认，去生成数字人视频",
                    route=chat_route,
                )
            )
        elif video_task.status in ("pending", "processing"):
            video_state, video_text = "current", f"生成中 {video_task.progress}%"
        elif video_task.status == "failed":
            video_state, video_text = "blocked", "生成失败"
            tasks.append(
                AttentionTaskResponse(
                    id=f"video-{video_task.id}",
                    title=latest_topic.title,
                    stage="数字人",
                    state="blocked",
                    status_text="视频生成失败，回聊天页重试",
                    route=chat_route,
                )
            )
        else:
            video_state, video_text = "completed", "已成片"
            published_count = await db.scalar(
                select(func.count(PublishRecord.id)).where(
                    PublishRecord.video_task_id == video_task.id,
                    PublishRecord.status == "published",
                )
            ) or 0
            if published_count:
                # 已完成的事项不进"需要你处理"列表（语义冲突）；
                # 每日推荐的置灰/打勾由 items.published 权威标记驱动
                publish_state, publish_text = "completed", f"已完成 · 发布 {published_count} 个平台"
            else:
                publish_state, publish_text = "current", "可发布"
                tasks.append(
                    AttentionTaskResponse(
                        id=f"publish-{video_task.id}",
                        title=latest_topic.title,
                        stage="发布",
                        state="current",
                        status_text="成片已就绪，可一键发布",
                        route=chat_route,
                    )
                )

    return WorkspaceSummaryResponse(
        route_stages=[
            RouteStageResponse(key="topic", label="选题", state="completed", status_text="完成"),
            RouteStageResponse(key="script", label="文案", state=script_state, status_text=script_text),
            RouteStageResponse(key="video", label="数字人", state=video_state, status_text=video_text),
            RouteStageResponse(key="publish", label="发布", state=publish_state, status_text=publish_text),
        ],
        attention_tasks=tasks,
        latest_topic=latest_topic,
        is_first_use=False,
        daily_topics=daily_topics,
    )
