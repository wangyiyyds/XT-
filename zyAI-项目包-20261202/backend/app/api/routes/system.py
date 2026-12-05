from fastapi import APIRouter
from fastapi import HTTPException, status
from sqlalchemy import select, text

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import GenerationModelSetting, SystemParameter
from app.schemas import (
    GenerationModelSettingResponse,
    GenerationModelSettingUpdate,
    PerformanceFormulaResponse,
    PerformanceFormulaUpdate,
    SystemParameterListResponse,
    SystemParameterResponse,
    SystemParameterUpdate,
)
from app.security import verify_sensitive_config_password
from app.services.capabilities import get_capabilities
from app.services.encryption import encrypt_token
from app.services.generation_model_settings import GENERATION_MODEL_CATALOG
from app.services.system_parameters import (
    SYSTEM_PARAMETER_DEFINITIONS,
    get_performance_formula,
    list_system_parameters,
    save_performance_formula,
)


router = APIRouter(tags=["system"])


def _require_sensitive_config_password(candidate: str) -> None:
    if not settings.sensitive_config_password.get_secret_value():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="服务器尚未配置敏感配置修改密码",
        )
    if not verify_sensitive_config_password(candidate):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="敏感配置修改密码不正确",
        )


def _model_response(
    provider: str,
    model: str,
    configured: GenerationModelSetting | None = None,
) -> GenerationModelSettingResponse:
    stored_key = bool(
        configured
        and (
            configured.deepseek_api_key_encrypted
            if provider == "deepseek"
            else configured.qwen_api_key_encrypted
        )
    )
    key_configured = bool(
        settings.deepseek_api_key if provider == "deepseek" else settings.llm_api_key
    ) or stored_key
    return GenerationModelSettingResponse(
        provider=provider,
        model=model,
        model_catalog=GENERATION_MODEL_CATALOG,
        api_key_configured=key_configured,
        missing_key_name=(
            None
            if key_configured
            else "DEEPSEEK_API_KEY" if provider == "deepseek" else "LLM_API_KEY"
        ),
    )


@router.get("/health")
async def health(db: DatabaseSession) -> dict:
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "service": settings.app_name}


@router.get("/system/capabilities")
async def capabilities() -> dict:
    return get_capabilities()


@router.get("/system/generation-model", response_model=GenerationModelSettingResponse)
async def generation_model_setting(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> GenerationModelSettingResponse:
    if not current_agent.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可查看模型配置")
    configured = await db.scalar(select(GenerationModelSetting).where(GenerationModelSetting.id == 1))
    return _model_response(
        configured.provider if configured else "qwen",
        configured.model if configured else settings.llm_model,
        configured,
    )


@router.put("/system/generation-model", response_model=GenerationModelSettingResponse)
async def update_generation_model_setting(
    payload: GenerationModelSettingUpdate,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> GenerationModelSettingResponse:
    if not current_agent.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可修改模型配置")
    _require_sensitive_config_password(payload.config_password.get_secret_value())
    configured = await db.scalar(select(GenerationModelSetting).where(GenerationModelSetting.id == 1))
    if configured is None:
        configured = GenerationModelSetting(id=1, model=payload.model)
        db.add(configured)
    configured.provider = payload.provider
    configured.model = payload.model
    key_field = (
        "deepseek_api_key_encrypted"
        if payload.provider == "deepseek"
        else "qwen_api_key_encrypted"
    )
    if payload.clear_api_key:
        setattr(configured, key_field, None)
    elif payload.api_key:
        setattr(configured, key_field, encrypt_token(payload.api_key))
    configured.updated_by_agent_id = current_agent.id
    await db.commit()
    return _model_response(configured.provider, configured.model, configured)


@router.get("/system/parameters", response_model=SystemParameterListResponse)
async def system_parameters(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> SystemParameterListResponse:
    if not current_agent.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可查看系统参数")
    items = await list_system_parameters(db)
    return SystemParameterListResponse(items=items, total=len(items))


@router.get("/system/performance-formula", response_model=PerformanceFormulaResponse)
async def performance_formula(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> dict:
    return await get_performance_formula(db)


@router.put("/system/performance-formula", response_model=PerformanceFormulaResponse)
async def update_performance_formula(
    payload: PerformanceFormulaUpdate,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> dict:
    if not current_agent.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可修改评分配置")
    _require_sensitive_config_password(payload.config_password.get_secret_value())
    return await save_performance_formula(
        db,
        weights=payload.weights.model_dump(),
        thresholds=payload.thresholds.model_dump(),
        total_score_threshold=payload.total_score_threshold,
        auto_import_enabled=payload.auto_import_enabled,
        updated_by_agent_id=current_agent.id,
    )


@router.put("/system/parameters/{parameter_key}", response_model=SystemParameterResponse)
async def update_system_parameter(
    parameter_key: str,
    payload: SystemParameterUpdate,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> SystemParameter:
    if not current_agent.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可修改系统参数")
    _require_sensitive_config_password(payload.config_password.get_secret_value())
    definition = SYSTEM_PARAMETER_DEFINITIONS.get(parameter_key)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="系统参数不存在")
    configured = await db.get(SystemParameter, parameter_key)
    if configured is None:
        configured = SystemParameter(
            key=parameter_key,
            value=payload.value.strip(),
            description=definition["description"],
        )
        db.add(configured)
    else:
        configured.value = payload.value.strip()
    configured.updated_by_agent_id = current_agent.id
    await db.commit()
    await db.refresh(configured)
    return configured
