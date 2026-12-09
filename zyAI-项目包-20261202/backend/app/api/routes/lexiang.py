from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Agent, LexiangSource
from app.schemas import (
    LexiangBindingCreateRequest,
    LexiangBindingListResponse,
    LexiangBindingResponse,
    LexiangCredentialsTestResponse,
    LexiangSpaceResponse,
    LexiangSyncRequest,
    LexiangSyncTriggerResponse,
    MessageResponse,
)
from app.services.errors import IntegrationNotConfigured, LexiangAPIError
from app.services.lexiang import get_lexiang_client
from app.services.lexiang_sync import bind_space, unbind_source
from app.tasks.dispatch import dispatch_lexiang_sync


router = APIRouter(prefix="/lexiang", tags=["lexiang"])


def _require_admin(current_agent: Agent) -> None:
    if not current_agent.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅超级管理员可管理乐享知识库",
        )


async def _get_binding(db: DatabaseSession, binding_id: int) -> LexiangSource:
    binding = await db.get(LexiangSource, binding_id)
    if binding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="乐享绑定不存在")
    return binding


@router.get("/spaces", response_model=list[LexiangSpaceResponse])
async def list_lexiang_spaces(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> list[LexiangSpaceResponse]:
    _require_admin(current_agent)
    try:
        client = get_lexiang_client()
        spaces = await client.list_spaces()
    except IntegrationNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LexiangAPIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    items: list[LexiangSpaceResponse] = []
    for space in spaces:
        space_id = str(space.get("id") or "")
        if not space_id:
            continue
        name = str((space.get("attributes") or {}).get("name") or space_id)
        items.append(LexiangSpaceResponse(space_id=space_id, name=name[:200]))
    return items


@router.post("/credentials/test", response_model=LexiangCredentialsTestResponse)
async def test_lexiang_credentials(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> LexiangCredentialsTestResponse:
    _require_admin(current_agent)
    if not settings.lexiang_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="乐享 AppKey/AppSecret 未配置",
        )
    try:
        client = get_lexiang_client()
        await client.get_access_token()
        spaces = await client.list_spaces()
    except LexiangAPIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return LexiangCredentialsTestResponse(
        configured=True,
        token_ok=True,
        spaces_count=len(spaces),
    )


@router.post(
    "/bindings",
    response_model=LexiangBindingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_lexiang_binding(
    payload: LexiangBindingCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> LexiangBindingResponse:
    _require_admin(current_agent)
    existing = await db.scalar(
        select(LexiangSource).where(LexiangSource.space_id == payload.space_id.strip())
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该乐享知识库已绑定",
        )
    try:
        binding = await bind_space(
            db,
            space_id=payload.space_id.strip(),
            name=payload.name.strip(),
            knowledge_base_id=payload.knowledge_base_id,
            created_by_agent_id=current_agent.id,
        )
    except IntegrationNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LexiangAPIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return LexiangBindingResponse.model_validate(binding)


@router.get("/bindings", response_model=LexiangBindingListResponse)
async def list_lexiang_bindings(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> LexiangBindingListResponse:
    _require_admin(current_agent)
    bindings = (
        await db.scalars(select(LexiangSource).order_by(LexiangSource.created_at.desc()))
    ).all()
    return LexiangBindingListResponse(
        items=[LexiangBindingResponse.model_validate(item) for item in bindings],
        total=len(bindings),
    )


@router.delete("/bindings/{binding_id}", response_model=MessageResponse)
async def delete_lexiang_binding(
    binding_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
    purge_documents: bool = Query(default=True),
) -> MessageResponse:
    _require_admin(current_agent)
    binding = await _get_binding(db, binding_id)
    if binding.sync_state == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="同步进行中，请等待完成后再解绑",
        )
    await unbind_source(db, binding, purge_documents=purge_documents)
    return MessageResponse(message="乐享知识库绑定已解除")


@router.post(
    "/bindings/{binding_id}/sync",
    response_model=LexiangSyncTriggerResponse,
)
async def trigger_lexiang_sync(
    binding_id: int,
    payload: LexiangSyncRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> LexiangSyncTriggerResponse:
    _require_admin(current_agent)
    binding = await _get_binding(db, binding_id)
    if binding.sync_state == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该乐享知识库正在同步中",
        )
    if not settings.lexiang_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="乐享 AppKey/AppSecret 未配置",
        )
    task_ref = dispatch_lexiang_sync(binding.id, payload.mode)
    return LexiangSyncTriggerResponse(
        task_ref=task_ref,
        message="同步任务已触发，请在绑定列表查看进度",
    )
