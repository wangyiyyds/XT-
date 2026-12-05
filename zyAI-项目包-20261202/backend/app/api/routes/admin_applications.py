from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import case, desc, func, select, update

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Agent, RefreshSession
from app.schemas import (
    RegistrationApplicationListResponse,
    RegistrationApplicationResponse,
    RegistrationApplicationRuntimeUpdate,
)


router = APIRouter(prefix="/admin/applications", tags=["admin-applications"])


def _require_admin(current_agent: Agent) -> None:
    if not current_agent.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅管理员可查看、审核和管理注册账号",
        )


@router.get("", response_model=RegistrationApplicationListResponse)
async def list_registration_applications(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    application_status: Literal["pending", "active"] | None = Query(
        default=None, alias="status"
    ),
    runtime_enabled: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> RegistrationApplicationListResponse:
    _require_admin(current_agent)
    filters = [Agent.is_admin.is_(False)]
    if application_status is not None:
        filters.append(Agent.status == application_status)
    if runtime_enabled is not None:
        filters.append(Agent.runtime_enabled.is_(runtime_enabled))

    total = await db.scalar(select(func.count(Agent.id)).where(*filters))
    items = list(
        await db.scalars(
            select(Agent)
            .where(*filters)
            .order_by(
                case((Agent.status == "pending", 0), else_=1),
                desc(Agent.created_at),
                desc(Agent.id),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return RegistrationApplicationListResponse(
        items=[RegistrationApplicationResponse.model_validate(item) for item in items],
        total=total or 0,
        page=page,
        page_size=page_size,
    )


@router.get("/{application_id}", response_model=RegistrationApplicationResponse)
async def get_registration_application(
    application_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Agent:
    _require_admin(current_agent)
    application = await db.scalar(
        select(Agent).where(Agent.id == application_id, Agent.is_admin.is_(False))
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="注册申请不存在")
    return application


@router.patch("/{application_id}/approve", response_model=RegistrationApplicationResponse)
async def approve_registration_application(
    application_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Agent:
    _require_admin(current_agent)
    application = await db.scalar(
        select(Agent)
        .where(Agent.id == application_id, Agent.is_admin.is_(False))
        .with_for_update()
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="注册申请不存在")
    if application.status == "active":
        return application
    if application.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该申请当前状态无法审核通过",
        )

    application.status = "active"
    application.runtime_enabled = True
    application.runtime_status_changed_at = datetime.now(timezone.utc)
    application.runtime_status_changed_by_agent_id = current_agent.id
    await db.commit()
    await db.refresh(application)
    return application


@router.patch(
    "/{application_id}/runtime-status",
    response_model=RegistrationApplicationResponse,
)
async def update_registration_application_runtime_status(
    application_id: int,
    payload: RegistrationApplicationRuntimeUpdate,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Agent:
    _require_admin(current_agent)
    application = await db.scalar(
        select(Agent)
        .where(Agent.id == application_id, Agent.is_admin.is_(False))
        .with_for_update()
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="注册账号不存在")
    if application.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="注册申请审核通过后才能修改运行状态",
        )
    if application.runtime_enabled is payload.enabled:
        return application

    now = datetime.now(timezone.utc)
    application.runtime_enabled = payload.enabled
    application.runtime_status_changed_at = now
    application.runtime_status_changed_by_agent_id = current_agent.id
    if not payload.enabled:
        application.auth_version += 1
        await db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.agent_id == application.id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    await db.commit()
    await db.refresh(application)
    return application
