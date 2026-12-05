from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import CurrentAgent, DatabaseSession, PersonaReadyAgent
from app.models import (
    ContentPlaybook,
    ContentPlaybookVersion,
    MatrixIdentity,
    MatrixIdentityVersion,
)
from app.schemas import (
    ContentPlaybookCreateRequest,
    ContentPlaybookListResponse,
    ContentPlaybookResponse,
    ContentPlaybookVersionCreateRequest,
    ContentPlaybookVersionResponse,
    ContentCitationResponse,
    ContentPackageAccountSnapshotResponse,
    ContentPackageIdentityProfileSnapshotResponse,
    ContentPackageIdentitySnapshotResponse,
    ContentPresetCopyRequest,
    DailyContentTaskCreateRequest,
    DailyContentTaskResponse,
    DefinitionStatusUpdateRequest,
    MatrixIdentityCreateRequest,
    MatrixIdentityListResponse,
    MatrixIdentityResponse,
    MatrixIdentityVersionCreateRequest,
    MatrixIdentityVersionResponse,
    MarketingContentPackageConfirmRequest,
    MarketingContentPackageDetailResponse,
    MarketingContentPackageListResponse,
    MarketingContentPackageNodeResponse,
    MarketingContentScriptDraftHandoffRequest,
    MarketingContentScriptDraftHandoffResponse,
    MarketingContentRevisionExecuteRequest,
    MarketingContentVideoHandoffIntentResponse,
    MarketingContentRevisionPreflightRequest,
    MarketingContentRevisionPreflightResponse,
)
from app.services.content_daily_tasks import (
    DailyContentPackageDetail,
    DailyContentPackageNode,
    DailyTaskBundle,
    DailyTaskServiceError,
    confirm_owned_daily_content_package,
    create_owned_daily_content_script_draft_handoff,
    create_daily_content_task,
    get_owned_daily_content_package,
    get_owned_daily_content_video_handoff_intent,
    get_owned_daily_task_bundle,
    list_owned_daily_content_packages,
    preflight_owned_daily_content_revision,
    queue_daily_content_task,
)
from app.services.content_definitions import (
    DefinitionReferenceError,
    create_identity,
    create_identity_version,
    create_playbook,
    create_playbook_version,
    create_xianting_playbook_copy,
    get_latest_identity_version,
    get_latest_playbook_version,
    get_owned_identity,
    get_owned_identity_version,
    get_owned_playbook,
    get_owned_playbook_version,
    list_identity_versions,
    list_owned_identities,
    list_owned_playbooks,
    list_playbook_versions,
    update_definition_status,
)
from app.services.content_marketing_contract import (
    ContentContractViolation,
    ContractErrorCode,
    IdempotencyAction,
)
from app.services.matrix_revisions import RevisionIntentViolation
from app.services.matrix_revision_execution import (
    RevisionExecutionViolation,
    execute_owned_daily_content_revision,
)


router = APIRouter(prefix="/content-marketing", tags=["content-marketing"])


def _not_found(label: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label}不存在")


def _reference_error(error: DefinitionReferenceError) -> HTTPException:
    http_status = (
        status.HTTP_404_NOT_FOUND if error.not_found else status.HTTP_422_UNPROCESSABLE_ENTITY
    )
    return HTTPException(status_code=http_status, detail=str(error))


def _contract_error(error: ContentContractViolation) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={"code": error.code.value, "message": str(error)},
    )


def _daily_task_error(error: DailyTaskServiceError) -> HTTPException:
    return HTTPException(
        status_code=error.http_status,
        detail={"code": error.code.value, "message": str(error)},
    )


def _daily_task_response(bundle: DailyTaskBundle) -> DailyContentTaskResponse:
    task = bundle.task
    return DailyContentTaskResponse(
        id=task.id,
        playbook_version_id=task.playbook_version_id,
        topic_id=task.topic_id,
        task_date=task.task_date,
        brief=task.brief,
        status=task.status,
        input_json=task.input_json,
        generation_params_json=task.generation_params_json,
        checkpoint_json=task.checkpoint_json,
        current_step=task.current_step,
        error_step=task.error_step,
        error_summary=task.error_summary,
        retry_count=task.retry_count,
        targets=bundle.targets,
        knowledge_snapshots=bundle.knowledge_snapshots,
        citation_state="not_loaded",
        citations=None,
        actual_citation_count=None,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _content_package_node_response(
    node: DailyContentPackageNode,
) -> MarketingContentPackageNodeResponse:
    identity = node.identity
    package = node.package
    return MarketingContentPackageNodeResponse(
        id=package.id,
        task_id=package.task_id,
        target_id=node.target_id,
        target_ordinal=node.target_ordinal,
        matrix_identity_version_id=package.matrix_identity_version_id,
        playbook_version_id=package.playbook_version_id,
        parent_package_id=package.parent_package_id,
        version=package.version,
        generation_type=package.generation_type,
        rewrite_type=package.rewrite_type,
        status=package.status,
        identity=ContentPackageIdentitySnapshotResponse(
            matrix_identity_version_id=identity.matrix_identity_version_id,
            matrix_identity_id=identity.matrix_identity_id,
            version=identity.version,
            name_snapshot=identity.name_snapshot,
            platform=identity.platform,
            profile=ContentPackageIdentityProfileSnapshotResponse(
                positioning=identity.positioning,
                persona=identity.persona,
                tone=identity.tone,
                audience=identity.audience,
                columns=identity.columns,
                ctas=identity.ctas,
            ),
            account=ContentPackageAccountSnapshotResponse(
                platform_nickname=identity.platform_nickname,
                platform_avatar=identity.platform_avatar,
                status=identity.account_status,
            ),
            created_at=identity.created_at,
        ),
        generated_dimensions_state="not_loaded",
        content_angle=None,
        opening_hook=None,
        tone=None,
        cta=None,
        created_at=package.created_at,
        confirmed_at=package.confirmed_at,
    )


def _content_package_detail_response(
    detail: DailyContentPackageDetail,
) -> MarketingContentPackageDetailResponse:
    package = detail.node.package
    node = _content_package_node_response(detail.node)
    return MarketingContentPackageDetailResponse(
        **node.model_dump(),
        content_json=package.content_json,
        generation_params_json=package.generation_params_json,
        compliance_json=package.compliance_json,
        similarity_json=package.similarity_json,
        citation_state="loaded",
        citations=[
            ContentCitationResponse(
                id=citation.id,
                generation_id=citation.generation_id,
                knowledge_base_id=citation.knowledge_base_id,
                knowledge_base_revision=citation.knowledge_base_revision,
                knowledge_document_id=citation.knowledge_document_id,
                knowledge_chunk_id=citation.knowledge_chunk_id,
                source_label=citation.source_label,
                excerpt=citation.excerpt,
                matched_fragment_count=citation.matched_fragment_count,
                used_fragment_count=citation.used_fragment_count,
                created_at=citation.created_at,
            )
            for citation in detail.citations
        ],
        actual_citation_count=len(detail.citations),
    )


async def _queue_task_action(
    *,
    db: DatabaseSession,
    current_agent: CurrentAgent,
    task_id: int,
    idempotency_key: str | None,
    action: IdempotencyAction,
) -> DailyContentTaskResponse:
    try:
        bundle = await queue_daily_content_task(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            idempotency_key=idempotency_key or "",
            action=action,
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return _daily_task_response(bundle)


async def _commit_or_conflict(
    db: DatabaseSession, *, message: str, refresh: object | None = None
) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        ) from exc
    if refresh is not None:
        await db.refresh(refresh)


async def _playbook_response(
    db: DatabaseSession, playbook: ContentPlaybook
) -> ContentPlaybookResponse:
    latest = await get_latest_playbook_version(
        db, playbook_id=playbook.id, agent_id=playbook.agent_id
    )
    if latest is None:
        raise RuntimeError("Content playbook has no version")
    return ContentPlaybookResponse(
        id=playbook.id,
        name=playbook.name,
        description=playbook.description,
        industry_key=playbook.industry_key,
        preset_key=playbook.preset_key,
        status=playbook.status,
        latest_version=latest,
        created_at=playbook.created_at,
        updated_at=playbook.updated_at,
    )


async def _identity_response(
    db: DatabaseSession, identity: MatrixIdentity
) -> MatrixIdentityResponse:
    latest = await get_latest_identity_version(
        db, identity_id=identity.id, agent_id=identity.agent_id
    )
    if latest is None:
        raise RuntimeError("Matrix identity has no version")
    return MatrixIdentityResponse(
        id=identity.id,
        name=identity.name,
        status=identity.status,
        latest_version=latest,
        created_at=identity.created_at,
        updated_at=identity.updated_at,
    )


@router.get("/playbooks", response_model=ContentPlaybookListResponse)
async def get_playbooks(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookListResponse:
    playbooks = await list_owned_playbooks(db, agent_id=current_agent.id)
    return ContentPlaybookListResponse(
        items=[await _playbook_response(db, item) for item in playbooks],
        total=len(playbooks),
    )


@router.post(
    "/playbooks",
    response_model=ContentPlaybookResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_playbook(
    payload: ContentPlaybookCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookResponse:
    try:
        playbook, _ = await create_playbook(
            db,
            agent_id=current_agent.id,
            name=payload.name,
            description=payload.description,
            industry_key=payload.industry_key,
            rules_json=payload.rules_json,
            change_summary=payload.change_summary,
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    await _commit_or_conflict(db, message="已有同名创作规则", refresh=playbook)
    return await _playbook_response(db, playbook)


@router.post(
    "/playbooks/presets/xianting-education",
    response_model=ContentPlaybookResponse,
    status_code=status.HTTP_201_CREATED,
)
async def copy_xianting_education_playbook(
    payload: ContentPresetCopyRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookResponse:
    try:
        playbook, _ = await create_xianting_playbook_copy(
            db, agent_id=current_agent.id, name=payload.name
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    await _commit_or_conflict(db, message="已有同名创作规则", refresh=playbook)
    return await _playbook_response(db, playbook)


@router.get("/playbooks/{playbook_id}", response_model=ContentPlaybookResponse)
async def get_playbook(
    playbook_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookResponse:
    playbook = await get_owned_playbook(db, playbook_id=playbook_id, agent_id=current_agent.id)
    if playbook is None:
        raise _not_found("创作规则")
    return await _playbook_response(db, playbook)


@router.patch(
    "/playbooks/{playbook_id}/status",
    response_model=ContentPlaybookResponse,
)
async def patch_playbook_status(
    playbook_id: int,
    payload: DefinitionStatusUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookResponse:
    playbook = await get_owned_playbook(db, playbook_id=playbook_id, agent_id=current_agent.id)
    if playbook is None:
        raise _not_found("创作规则")
    try:
        update_definition_status(playbook, payload.status)
    except ContentContractViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code.value, "message": str(exc)},
        ) from exc
    await db.commit()
    await db.refresh(playbook)
    return await _playbook_response(db, playbook)


@router.get(
    "/playbooks/{playbook_id}/versions",
    response_model=list[ContentPlaybookVersionResponse],
)
async def get_playbook_versions(
    playbook_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> list[ContentPlaybookVersion]:
    playbook = await get_owned_playbook(db, playbook_id=playbook_id, agent_id=current_agent.id)
    if playbook is None:
        raise _not_found("创作规则")
    return await list_playbook_versions(db, playbook_id=playbook.id, agent_id=current_agent.id)


@router.post(
    "/playbooks/{playbook_id}/versions",
    response_model=ContentPlaybookVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_playbook_version(
    playbook_id: int,
    payload: ContentPlaybookVersionCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookVersion:
    playbook = await get_owned_playbook(db, playbook_id=playbook_id, agent_id=current_agent.id)
    if playbook is None:
        raise _not_found("创作规则")
    try:
        version = await create_playbook_version(
            db,
            playbook=playbook,
            rules_json=payload.rules_json,
            change_summary=payload.change_summary,
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    except DefinitionReferenceError as exc:
        raise _reference_error(exc) from exc
    await _commit_or_conflict(db, message="规则版本已变化，请刷新后重试", refresh=version)
    return version


@router.get(
    "/playbooks/{playbook_id}/versions/{version_id}",
    response_model=ContentPlaybookVersionResponse,
)
async def get_playbook_version(
    playbook_id: int,
    version_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ContentPlaybookVersion:
    version = await get_owned_playbook_version(
        db,
        playbook_id=playbook_id,
        version_id=version_id,
        agent_id=current_agent.id,
    )
    if version is None:
        raise _not_found("规则版本")
    return version


@router.get("/identities", response_model=MatrixIdentityListResponse)
async def get_identities(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MatrixIdentityListResponse:
    identities = await list_owned_identities(db, agent_id=current_agent.id)
    return MatrixIdentityListResponse(
        items=[await _identity_response(db, item) for item in identities],
        total=len(identities),
    )


@router.post(
    "/identities",
    response_model=MatrixIdentityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_identity(
    payload: MatrixIdentityCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MatrixIdentityResponse:
    try:
        identity, _ = await create_identity(
            db,
            agent_id=current_agent.id,
            name=payload.name,
            platform=payload.platform,
            social_account_id=payload.social_account_id,
            profile_json=payload.profile.model_dump(),
        )
    except DefinitionReferenceError as exc:
        raise _reference_error(exc) from exc
    await _commit_or_conflict(db, message="已有同名矩阵身份", refresh=identity)
    return await _identity_response(db, identity)


@router.post(
    "/tasks",
    response_model=DailyContentTaskResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_daily_content_task(
    payload: DailyContentTaskCreateRequest,
    current_agent: PersonaReadyAgent,
    db: DatabaseSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> DailyContentTaskResponse:
    try:
        bundle = await create_daily_content_task(
            db,
            agent_id=current_agent.id,
            idempotency_key=idempotency_key or "",
            payload=payload.model_dump(mode="json"),
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return _daily_task_response(bundle)


@router.post("/tasks/{task_id}/queue", response_model=DailyContentTaskResponse)
async def queue_daily_task(
    task_id: int,
    current_agent: PersonaReadyAgent,
    db: DatabaseSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> DailyContentTaskResponse:
    return await _queue_task_action(
        db=db,
        current_agent=current_agent,
        task_id=task_id,
        idempotency_key=idempotency_key,
        action=IdempotencyAction.EXECUTE_TASK,
    )


@router.post("/tasks/{task_id}/retry", response_model=DailyContentTaskResponse)
async def retry_daily_task(
    task_id: int,
    current_agent: PersonaReadyAgent,
    db: DatabaseSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> DailyContentTaskResponse:
    return await _queue_task_action(
        db=db,
        current_agent=current_agent,
        task_id=task_id,
        idempotency_key=idempotency_key,
        action=IdempotencyAction.RETRY_TASK,
    )


@router.get("/tasks/{task_id}", response_model=DailyContentTaskResponse)
async def get_daily_content_task(
    task_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> DailyContentTaskResponse:
    bundle = await get_owned_daily_task_bundle(
        db,
        agent_id=current_agent.id,
        task_id=task_id,
    )
    if bundle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": ContractErrorCode.DAILY_TASK_NOT_FOUND.value,
                "message": "Daily content task not found.",
            },
        )
    return _daily_task_response(bundle)


@router.get(
    "/tasks/{task_id}/packages",
    response_model=MarketingContentPackageListResponse,
)
async def get_daily_content_packages(
    task_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> MarketingContentPackageListResponse:
    try:
        package_page = await list_owned_daily_content_packages(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            page=page,
            page_size=page_size,
        )
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return MarketingContentPackageListResponse(
        items=[_content_package_node_response(item) for item in package_page.items],
        total=package_page.total,
        page=package_page.page,
        page_size=package_page.page_size,
    )


@router.get(
    "/tasks/{task_id}/packages/{package_id}",
    response_model=MarketingContentPackageDetailResponse,
)
async def get_daily_content_package(
    task_id: int,
    package_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MarketingContentPackageDetailResponse:
    try:
        detail = await get_owned_daily_content_package(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            package_id=package_id,
        )
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return _content_package_detail_response(detail)


@router.post(
    "/tasks/{task_id}/packages/{package_id}/confirm",
    response_model=MarketingContentPackageDetailResponse,
)
async def confirm_daily_content_package(
    task_id: int,
    package_id: int,
    _payload: MarketingContentPackageConfirmRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MarketingContentPackageDetailResponse:
    try:
        detail = await confirm_owned_daily_content_package(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            package_id=package_id,
        )
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return _content_package_detail_response(detail)


@router.get(
    "/tasks/{task_id}/packages/{package_id}/video-handoff-intent",
    response_model=MarketingContentVideoHandoffIntentResponse,
)
async def get_daily_content_video_handoff_intent(
    task_id: int,
    package_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MarketingContentVideoHandoffIntentResponse:
    try:
        intent = await get_owned_daily_content_video_handoff_intent(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            package_id=package_id,
        )
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return MarketingContentVideoHandoffIntentResponse(
        package_id=intent.package_id,
        task_id=intent.task_id,
        topic_id=intent.topic_id,
        matrix_identity_version_id=intent.matrix_identity_version_id,
        title=intent.title,
        body_sections=list(intent.body_sections),
    )


@router.post(
    "/tasks/{task_id}/packages/{package_id}/script-draft-handoff",
    response_model=MarketingContentScriptDraftHandoffResponse,
)
async def post_daily_content_script_draft_handoff(
    task_id: int,
    package_id: int,
    _payload: MarketingContentScriptDraftHandoffRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> MarketingContentScriptDraftHandoffResponse:
    try:
        result = await create_owned_daily_content_script_draft_handoff(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            package_id=package_id,
            idempotency_key=idempotency_key or "",
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    return MarketingContentScriptDraftHandoffResponse(
        handoff_state=result.handoff_state,
        requires_script_plan=result.requires_script_plan,
        package_id=result.package_id,
        package_version=result.package_version,
        task_id=result.task_id,
        topic_id=result.topic_id,
        matrix_identity_version_id=result.matrix_identity_version_id,
        script_id=result.script_id,
        script_status=result.script_status,
    )


@router.post(
    "/tasks/{task_id}/packages/{package_id}/revision-preflight",
    response_model=MarketingContentRevisionPreflightResponse,
)
async def post_daily_content_revision_preflight(
    task_id: int,
    package_id: int,
    payload: MarketingContentRevisionPreflightRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MarketingContentRevisionPreflightResponse:
    try:
        intent = await preflight_owned_daily_content_revision(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            package_id=package_id,
            revision_type=payload.revision_type,
            instruction=payload.instruction,
        )
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    except RevisionIntentViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    return MarketingContentRevisionPreflightResponse(
        parent_package_id=intent.parent_package_id,
        task_id=intent.task_id,
        matrix_identity_version_id=intent.matrix_identity_version_id,
        playbook_version_id=intent.playbook_version_id,
        revision_type=intent.rewrite_type.value,
        instruction=intent.instruction,
    )


@router.post(
    "/tasks/{task_id}/packages/{package_id}/revisions",
    response_model=MarketingContentPackageDetailResponse,
)
async def post_daily_content_revision(
    task_id: int,
    package_id: int,
    payload: MarketingContentRevisionExecuteRequest,
    current_agent: PersonaReadyAgent,
    db: DatabaseSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> MarketingContentPackageDetailResponse:
    try:
        detail = await execute_owned_daily_content_revision(
            db,
            agent_id=current_agent.id,
            task_id=task_id,
            package_id=package_id,
            revision_type=payload.revision_type,
            instruction=payload.instruction,
            expected_parent_version=payload.expected_parent_version,
            idempotency_key=idempotency_key or "",
        )
    except ContentContractViolation as exc:
        raise _contract_error(exc) from exc
    except DailyTaskServiceError as exc:
        raise _daily_task_error(exc) from exc
    except RevisionExecutionViolation as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    except RevisionIntentViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    return _content_package_detail_response(detail)


@router.get("/identities/{identity_id}", response_model=MatrixIdentityResponse)
async def get_identity(
    identity_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MatrixIdentityResponse:
    identity = await get_owned_identity(db, identity_id=identity_id, agent_id=current_agent.id)
    if identity is None:
        raise _not_found("矩阵身份")
    return await _identity_response(db, identity)


@router.patch(
    "/identities/{identity_id}/status",
    response_model=MatrixIdentityResponse,
)
async def patch_identity_status(
    identity_id: int,
    payload: DefinitionStatusUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MatrixIdentityResponse:
    identity = await get_owned_identity(db, identity_id=identity_id, agent_id=current_agent.id)
    if identity is None:
        raise _not_found("矩阵身份")
    try:
        update_definition_status(identity, payload.status)
    except ContentContractViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code.value, "message": str(exc)},
        ) from exc
    await db.commit()
    await db.refresh(identity)
    return await _identity_response(db, identity)


@router.get(
    "/identities/{identity_id}/versions",
    response_model=list[MatrixIdentityVersionResponse],
)
async def get_identity_versions(
    identity_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> list[MatrixIdentityVersion]:
    identity = await get_owned_identity(db, identity_id=identity_id, agent_id=current_agent.id)
    if identity is None:
        raise _not_found("矩阵身份")
    return await list_identity_versions(db, identity_id=identity.id, agent_id=current_agent.id)


@router.post(
    "/identities/{identity_id}/versions",
    response_model=MatrixIdentityVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_identity_version(
    identity_id: int,
    payload: MatrixIdentityVersionCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MatrixIdentityVersion:
    identity = await get_owned_identity(db, identity_id=identity_id, agent_id=current_agent.id)
    if identity is None:
        raise _not_found("矩阵身份")
    try:
        version = await create_identity_version(
            db,
            identity=identity,
            platform=payload.platform,
            social_account_id=payload.social_account_id,
            profile_json=payload.profile.model_dump(),
        )
    except DefinitionReferenceError as exc:
        raise _reference_error(exc) from exc
    await _commit_or_conflict(db, message="矩阵身份版本已变化，请刷新后重试", refresh=version)
    return version


@router.get(
    "/identities/{identity_id}/versions/{version_id}",
    response_model=MatrixIdentityVersionResponse,
)
async def get_identity_version(
    identity_id: int,
    version_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MatrixIdentityVersion:
    version = await get_owned_identity_version(
        db,
        identity_id=identity_id,
        version_id=version_id,
        agent_id=current_agent.id,
    )
    if version is None:
        raise _not_found("矩阵身份版本")
    return version
