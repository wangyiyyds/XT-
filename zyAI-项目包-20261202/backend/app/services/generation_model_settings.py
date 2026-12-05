from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import GenerationModelSetting
from app.services.encryption import decrypt_token


GENERATION_MODEL_CATALOG = {
    "qwen": ["qwen-max", "qwen-plus", "qwen-turbo"],
    "deepseek": ["deepseek-v4-flash", "deepseek-v4-pro"],
}


async def get_generation_model(db: AsyncSession) -> tuple[str, str, str]:
    configured = await db.scalar(
        select(GenerationModelSetting).where(GenerationModelSetting.id == 1)
    )
    if configured:
        encrypted = (
            configured.deepseek_api_key_encrypted
            if configured.provider == "deepseek"
            else configured.qwen_api_key_encrypted
        )
        fallback = settings.deepseek_api_key if configured.provider == "deepseek" else settings.llm_api_key
        return configured.provider, configured.model, decrypt_token(encrypted) if encrypted else fallback
    provider = settings.llm_provider
    fallback = settings.deepseek_api_key if provider == "deepseek" else settings.llm_api_key
    return provider, settings.llm_model, fallback
