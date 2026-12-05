from fastapi import APIRouter
from sqlalchemy import select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Conversation, Script, Topic
from app.schemas import AttentionTaskResponse, RouteStageResponse, WorkspaceSummaryResponse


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
                RouteStageResponse(key="topic", label="选题", state="current", status_text="待开始"),
                RouteStageResponse(key="script", label="文案", state="waiting", status_text="等待选题"),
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

    return WorkspaceSummaryResponse(
        route_stages=[
            RouteStageResponse(key="topic", label="选题", state="completed", status_text="完成"),
            RouteStageResponse(key="script", label="文案", state=script_state, status_text=script_text),
        ],
        attention_tasks=tasks,
        latest_topic=latest_topic,
        is_first_use=False,
    )
