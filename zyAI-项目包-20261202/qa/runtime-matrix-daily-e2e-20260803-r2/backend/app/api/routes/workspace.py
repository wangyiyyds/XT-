from fastapi import APIRouter
from sqlalchemy import select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Conversation, PublishRecord, Script, Topic, VideoTask
from app.schemas import (
    AttentionTaskResponse,
    RouteStageResponse,
    WorkspaceSummaryResponse,
)


router = APIRouter(prefix="/workspace", tags=["workspace"])


@router.get("/summary", response_model=WorkspaceSummaryResponse)
async def summary(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> WorkspaceSummaryResponse:
    latest_topic = await db.scalar(
        select(Topic)
        .where(Topic.agent_id == current_agent.id)
        .order_by(Topic.updated_at.desc())
        .limit(1)
    )
    if latest_topic is None:
        return WorkspaceSummaryResponse(
            route_stages=[
                RouteStageResponse(
                    key="topic", label="选题", state="current", status_text="待开始"
                ),
                RouteStageResponse(
                    key="script", label="文案", state="waiting", status_text="等待选题"
                ),
                RouteStageResponse(
                    key="video", label="视频", state="waiting", status_text="等待方案"
                ),
                RouteStageResponse(
                    key="publish", label="分发", state="waiting", status_text="等待视频"
                ),
                RouteStageResponse(
                    key="interaction", label="互动", state="waiting", status_text="等待发布"
                ),
            ],
            attention_tasks=[],
            latest_topic=None,
            is_first_use=True,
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
    publish_state = "waiting"
    publish_text = "等待视频"
    interaction_state = "waiting"
    interaction_text = "等待发布"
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
        video_state = "waiting"
        video_text = "等待方案"
    elif latest_script.status == "draft":
        script_state = "current"
        script_text = "等待确认"
        tasks.append(
            AttentionTaskResponse(
                id=f"script-{latest_script.id}",
                title=latest_script.title,
                stage="文案",
                state="waiting",
                status_text="等待方案确认",
                route=f"/content/scripts/{latest_script.id}/edit",
            )
        )
        video_state = "waiting"
        video_text = "等待确认"
    else:
        script_state = "completed"
        script_text = "已确认"
        latest_video = await db.scalar(
            select(VideoTask)
            .where(
                VideoTask.script_id == latest_script.id,
                VideoTask.agent_id == current_agent.id,
            )
            .order_by(VideoTask.created_at.desc())
            .limit(1)
        )
        if latest_video is None:
            video_state = "current"
            video_text = "待生成"
            tasks.append(
                AttentionTaskResponse(
                    id=f"script-{latest_script.id}",
                    title=latest_script.title,
                    stage="视频",
                    state="current",
                    status_text="等待生成视频",
                    route=f"/content/scripts/{latest_script.id}/video",
                )
            )
        elif latest_video.status == "failed":
            video_state = "blocked"
            video_text = "生成失败"
            tasks.append(
                AttentionTaskResponse(
                    id=f"video-{latest_video.id}",
                    title=latest_script.title,
                    stage="视频",
                    state="blocked",
                    status_text="检查错误并重试",
                    route=f"/content/videos/{latest_video.id}",
                )
            )
        elif latest_video.status in {"pending", "processing"}:
            video_state = "current"
            video_text = (
                f"生成中 {latest_video.progress}%"
                if latest_video.status == "processing"
                else "等待处理"
            )
            tasks.append(
                AttentionTaskResponse(
                    id=f"video-{latest_video.id}",
                    title=latest_script.title,
                    stage="视频",
                    state="current",
                    status_text=video_text,
                    route=f"/content/videos/{latest_video.id}",
                )
            )
        else:
            video_state = "completed"
            video_text = "已生成"
            latest_publish = await db.scalar(
                select(PublishRecord)
                .where(
                    PublishRecord.video_task_id == latest_video.id,
                    PublishRecord.agent_id == current_agent.id,
                )
                .order_by(PublishRecord.created_at.desc())
                .limit(1)
            )
            if latest_publish is None:
                publish_state = "current"
                publish_text = "待分发"
                tasks.append(
                    AttentionTaskResponse(
                        id=f"video-{latest_video.id}",
                        title=latest_script.title,
                        stage="分发",
                        state="current",
                        status_text="选择发布平台",
                        route=f"/content/videos/{latest_video.id}/publish",
                    )
                )
            elif latest_publish.status == "failed":
                publish_state = "blocked"
                publish_text = "发布失败"
                tasks.append(
                    AttentionTaskResponse(
                        id=f"publish-{latest_publish.id}",
                        title=latest_publish.title,
                        stage="分发",
                        state="blocked",
                        status_text="检查授权并重试",
                        route="/content?tab=publish",
                    )
                )
            elif latest_publish.status in {
                "pending",
                "scheduled",
                "publishing",
                "pending_review",
                "waiting_manual",
            }:
                publish_state = "current"
                publish_text = {
                    "pending": "等待发布",
                    "scheduled": "定时发布",
                    "publishing": "发布中",
                    "pending_review": "平台审核",
                    "waiting_manual": "待手动发布",
                }[latest_publish.status]
                tasks.append(
                    AttentionTaskResponse(
                        id=f"publish-{latest_publish.id}",
                        title=latest_publish.title,
                        stage="分发",
                        state="waiting",
                        status_text=publish_text,
                        route="/content?tab=publish",
                    )
                )
            else:
                publish_state = "completed"
                publish_text = "已发布"
                interaction_state = "current"
                interaction_text = "待跟进"
                tasks.append(
                    AttentionTaskResponse(
                        id=f"publish-{latest_publish.id}",
                        title=latest_publish.title,
                        stage="互动",
                        state="current",
                        status_text="查看评论与私信",
                        route="/interaction",
                    )
                )

    return WorkspaceSummaryResponse(
        route_stages=[
            RouteStageResponse(key="topic", label="选题", state="completed", status_text="完成"),
            RouteStageResponse(
                key="script",
                label="文案",
                state=script_state,
                status_text=script_text,
            ),
            RouteStageResponse(
                key="video",
                label="视频",
                state=video_state,
                status_text=video_text,
            ),
            RouteStageResponse(
                key="publish",
                label="分发",
                state=publish_state,
                status_text=publish_text,
            ),
            RouteStageResponse(
                key="interaction",
                label="互动",
                state=interaction_state,
                status_text=interaction_text,
            ),
        ],
        attention_tasks=tasks,
        latest_topic=latest_topic,
        is_first_use=False,
    )
