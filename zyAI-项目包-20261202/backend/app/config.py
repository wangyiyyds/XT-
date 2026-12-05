from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "先霆招生获客系统"
    environment: Literal["development", "test", "production"] = "development"
    api_v1_prefix: str = "/api/v1"
    admin_phones: str = ""

    database_url: str = "sqlite+aiosqlite:///./.local/content_platform.db"
    redis_url: str = "redis://localhost:6379/0"
    auto_create_schema: bool = True
    task_mode: Literal["inline", "celery"] = "inline"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    jwt_secret: str = "development-only-change-this-secret-key"
    token_encryption_key: str = "development-only-token-encryption-key"
    sensitive_config_password: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24
    jwt_refresh_expire_days: int = 30
    refresh_cookie_secure: bool = False
    frontend_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"],
    )

    sms_provider: Literal["console", "aliyun", "disabled"] = "console"
    sms_access_key: str = ""
    sms_secret_key: str = ""
    sms_sign_name: str = ""
    sms_template_code: str = ""
    sms_endpoint: str = "dysmsapi.aliyuncs.com"

    llm_provider: Literal["mock", "qwen", "deepseek", "disabled"] = "mock"
    llm_api_key: str = ""
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_model: str = "qwen-max"
    llm_enable_thinking: bool = True
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    content_only_mode: bool = False

    tts_provider: Literal["aliyun", "disabled"] = "disabled"
    tts_access_key: str = ""
    tts_secret_key: str = ""
    tts_app_key: str = ""
    tts_region: str = "cn-shanghai"
    tts_endpoint: str = "https://nls-gateway-cn-shanghai.aliyuncs.com/stream/v1/tts"

    stock_provider: Literal["pexels", "disabled"] = "disabled"
    stock_api_key: str = ""
    stock_base_url: str = "https://api.pexels.com"

    storage_provider: Literal["local", "oss"] = "local"
    public_base_url: str = "http://127.0.0.1:8000"
    oss_access_key: str = ""
    oss_secret_key: str = ""
    oss_bucket: str = ""
    oss_region: str = "oss-cn-hangzhou"
    oss_endpoint: str = ""
    oss_public_base_url: str = ""

    ffmpeg_path: str = "ffmpeg"
    bgm_default_path: str = ""
    video_work_root: str = ".local/video-jobs"
    local_media_root: str = ".local/media"
    video_default_provider: Literal[
        "classic", "seedance_2", "gemini_omni", "happyhorse"
    ] = "classic"

    seedance_api_key: str = ""
    seedance_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    seedance_model: str = "doubao-seedance-2-0-260128"
    seedance_poll_interval: int = Field(default=10, ge=3, le=60)
    seedance_cny_per_second: float | None = Field(default=None, gt=0)

    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_video_model: str = "gemini-omni-flash-preview"
    gemini_estimated_usd_per_second: float = Field(default=0.10136, ge=0)

    happyhorse_api_key: str = ""
    happyhorse_base_url: str = "https://dashscope.aliyuncs.com/api/v1"
    happyhorse_model: str = "happyhorse-1.1-t2v"
    happyhorse_poll_interval: int = Field(default=15, ge=3, le=60)
    happyhorse_cny_per_second: float = Field(default=0.9, gt=0)
    video_quote_expires_seconds: int = Field(default=600, ge=60, le=3600)
    ai_video_timeout: int = Field(default=900, ge=60, le=1800)
    ai_video_max_bytes: int = Field(default=209_715_200, ge=1_048_576)

    douyin_client_key: str = ""
    douyin_client_secret: str = ""
    douyin_redirect_uri: str = ""
    douyin_api_base: str = "https://open.douyin.com"
    douyin_scopes: str = "user_info,video.create.bind,video.data,video.comment"
    douyin_message_list_path: str = ""
    douyin_message_send_path: str = ""

    kuaishou_app_id: str = ""
    kuaishou_app_secret: str = ""
    kuaishou_redirect_uri: str = ""
    kuaishou_api_base: str = "https://open.kuaishou.com"
    kuaishou_scopes: str = "user_info,user_video_publish,user_video_info"
    kuaishou_comment_list_path: str = ""
    kuaishou_comment_reply_path: str = ""

    wechat_publish_mode: Literal["manual", "official"] = "manual"
    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    wechat_api_base: str = ""
    wechat_access_token: str = ""
    wechat_upload_path: str = ""
    wechat_publish_path: str = ""

    webhook_secret: str = ""
    external_http_timeout: int = Field(default=60, ge=5, le=300)

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("frontend_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("jwt_secret")
    @classmethod
    def validate_secret(cls, value: str, info) -> str:
        environment = info.data.get("environment", "development")
        if environment == "production" and len(value) < 32:
            raise ValueError("生产环境 JWT_SECRET 至少需要 32 个字符")
        return value

    @field_validator("token_encryption_key")
    @classmethod
    def validate_encryption_key(cls, value: str, info) -> str:
        environment = info.data.get("environment", "development")
        if environment == "production" and len(value) < 32:
            raise ValueError("生产环境 TOKEN_ENCRYPTION_KEY 至少需要 32 个字符")
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def admin_phone_set(self) -> set[str]:
        return {item.strip() for item in self.admin_phones.split(",") if item.strip()}

    @property
    def project_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def resolve_project_path(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else self.project_root / "backend" / path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
