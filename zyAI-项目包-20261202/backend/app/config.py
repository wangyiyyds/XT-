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
        "classic", "seedance_2", "gemini_omni", "happyhorse", "volc_avatar"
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

    # 火山引擎智能视觉·数字人视频合成（AK/SK 签名；形象 resource_id 在智能视觉后台获取，
    # 官方试用形象 250623-zhibo-linyunzhi；输入为公网可达的音频 URL，本地联调需 OSS/公网存储）
    volc_access_key: str = ""
    volc_secret_key: str = ""
    volc_region: str = "cn-north-1"
    volc_visual_base_url: str = "https://visual.volcengineapi.com"
    volc_avatar_resource_id: str = "250623-zhibo-linyunzhi"
    # 数字人合成 req_key（工单确认可用入口）：
    # OmniHuman2.0=realman_avatar_picture_omni20_cvtob（CVSync2Async 接口族 + image_urls 数组）
    # 克隆形象离线合成=realman_avatar_creation_task（CVSubmitTask + resource_id）
    volc_avatar_req_key: str = "realman_avatar_picture_omni20_cvtob"
    volc_avatar_poll_interval: int = Field(default=15, ge=3, le=60)
    volc_avatar_cny_per_second: float | None = Field(default=None, gt=0)
    # 文案确认后自动建数字人任务（默认关；开启前必须配置单价，防无声计费）
    volc_avatar_auto: bool = False
    # 聊天定稿→数字人：口播字数预算上限（中文约4字/秒；45字≈10秒≈5元）。
    # 0 = 不限制：超字自动精简/确认超预算整套闸门停用，成片费用按实际时长计费
    avatar_max_narration_chars: int = Field(default=45, ge=0, le=1200)
    digital_human_voice_type: str = "female_warm"
    # OmniHuman 路线的真人形象照片：方案 B 用本地路径（VOLC_AVATAR_IMAGE_PATH），
    # 每次任务临时上传为对象级 public-read 直链、成片后随音频一起删除，桶不长期公开。
    # 高级场景也可直接给稳定公网 URL（VOLC_AVATAR_IMAGE_URL，二者取一，本地路径优先）。
    volc_avatar_image_path: str = ""
    volc_avatar_image_url: str = ""
    # 豆包语音合成大模型（数字人口播首选火山自家 TTS；未配置则回退阿里云 NLS）
    # API Key 在 火山控制台【豆包语音】→【API Key 管理】，音色 ID 在【音色库】
    volc_tts_api_key: str = ""
    volc_tts_resource_id: str = "seed-tts-2.0"
    volc_tts_speaker: str = "zh_female_vv_uranus_bigtts"
    volc_tts_base_url: str = "https://openspeech.bytedance.com"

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

    # 浏览器自动化发布（Playwright 有头 + 平台×账号独立 persistent profile，扫码登录）。
    # 违反平台 ToS 有封号风险：低频发布、单 IP 少量账号，账号安全由使用者自负。
    browser_enabled: bool = False
    browser_profile_root: str = ".local/browser-profiles"
    browser_work_root: str = ".local/browser-jobs"
    browser_channel: Literal["chrome", "msedge", "chromium"] = "chrome"
    browser_headless: bool = False
    browser_slow_mo_ms: int = Field(default=120, ge=0, le=500)
    browser_action_delay_min: float = Field(default=0.4, ge=0.0, le=5.0)
    browser_action_delay_max: float = Field(default=1.6, ge=0.1, le=10.0)
    browser_login_session_timeout: int = Field(default=300, ge=60, le=900)
    browser_publish_timeout: int = Field(default=900, ge=120, le=3600)
    browser_lock_wait_seconds: int = Field(default=1800, ge=60, le=7200)
    browser_auto_login_session: bool = True
    browser_stale_after_hours: int = Field(default=12, ge=1, le=168)
    browser_collect_batch: int = Field(default=2, ge=1, le=5)
    browser_min_publish_gap_hours: int = Field(default=2, ge=0, le=72)

    # 腾讯乐享知识库 OpenAPI（凭证在乐享企业管理后台【开发】-【接口凭证管理】创建，
    # 部署机出口 IP 需加入可信 IP 白名单；未配置时乐享功能整体静默关闭）
    lexiang_api_base: str = "https://lxapi.lexiangla.com/cgi-bin"
    lexiang_app_key: str = ""
    lexiang_app_secret: str = ""
    lexiang_staff_id: str = "system-bot"
    lexiang_team_id: str = ""
    lexiang_page_size: int = Field(default=100, ge=1, le=100)
    lexiang_min_interval: float = Field(default=0.1, ge=0.0)
    lexiang_sync_interval_minutes: int = Field(default=30, ge=1, le=1440)

    # 每日推荐选题（celery beat 每天 daily_topics_hour 点为各用户生成当日矩阵类型选题）
    daily_topics_enabled: bool = True
    daily_topics_hour: int = Field(default=7, ge=0, le=23)
    daily_topics_count: int = Field(default=3, ge=1, le=5)
    daily_topics_dedup_days: int = Field(default=7, ge=1, le=30)
    daily_topics_max_agents: int = Field(default=0, ge=0)

    # Embedding（默认复用 LLM_API_KEY / LLM_BASE_URL，DashScope OpenAI 兼容 /embeddings）
    embedding_provider: Literal["dashscope", "mock", "disabled"] = "dashscope"
    embedding_api_key: str = ""
    embedding_base_url: str = ""
    embedding_model: str = "text-embedding-v4"
    embedding_dimensions: int = Field(default=1024, ge=64, le=2048)
    embedding_batch_size: int = Field(default=10, ge=1, le=10)

    # Milvus 向量库（留空 = 向量路径整体关闭，检索自动降级为关键词模式）
    milvus_uri: str = ""
    milvus_token: str = ""
    milvus_collection: str = "knowledge_chunks"
    milvus_timeout: float = Field(default=5.0, ge=1.0, le=30.0)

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

    @field_validator("volc_avatar_cny_per_second", mode="before")
    @classmethod
    def empty_price_as_none(cls, value: object) -> object:
        # .env 里留空（VOLC_AVATAR_CNY_PER_SECOND=）视为未配置单价，而不是解析错误
        if isinstance(value, str) and not value.strip():
            return None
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
    def lexiang_configured(self) -> bool:
        return bool(self.lexiang_app_key and self.lexiang_app_secret)

    @property
    def embedding_api_key_resolved(self) -> str:
        return self.embedding_api_key or self.llm_api_key

    @property
    def embedding_base_url_resolved(self) -> str:
        return (self.embedding_base_url or self.llm_base_url).rstrip("/")

    @property
    def vector_ready(self) -> bool:
        """Milvus 与 embedding 均可用时才走向量检索/入库；任一缺失即整体降级。"""
        if not self.milvus_uri or self.embedding_provider == "disabled":
            return False
        if self.embedding_provider == "mock":
            return True
        return bool(self.embedding_api_key_resolved)

    @property
    def volc_avatar_configured(self) -> bool:
        return bool(self.volc_access_key and self.volc_secret_key and self.volc_avatar_resource_id)

    @property
    def browser_ready(self) -> bool:
        """浏览器自动发布可用 = 总开关开启且 playwright 可导入（find_spec 不真正 import，零成本）。"""
        if not self.browser_enabled:
            return False
        import importlib.util

        return importlib.util.find_spec("playwright") is not None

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
