from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)


class MessageResponse(BaseModel):
    message: str


class StrictRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SmsCodeRequest(BaseModel):
    phone: str = Field(pattern=r"^1[3-9]\d{9}$")
    purpose: Literal["register", "login", "change_password", "reset_password"] = "register"


class SmsCodeResponse(BaseModel):
    message: str
    cooldown_seconds: int = 60
    expires_in_seconds: int = 300
    dev_code: str | None = None


class RegisterRequest(BaseModel):
    phone: str = Field(pattern=r"^1[3-9]\d{9}$")
    password: str = Field(min_length=8, max_length=72)
    code: str = Field(pattern=r"^\d{6}$")
    nickname: str = Field(min_length=1, max_length=50)
    privacy_agreed: bool

    @field_validator("password")
    @classmethod
    def password_complexity(cls, value: str) -> str:
        if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
            raise ValueError("密码至少包含一个字母和一个数字")
        return value

    @model_validator(mode="after")
    def require_privacy_agreement(self) -> RegisterRequest:
        if not self.privacy_agreed:
            raise ValueError("注册前需同意用户协议和隐私政策")
        return self


class RegistrationApplicationSubmittedResponse(BaseModel):
    application_id: int
    status: Literal["pending"] = "pending"
    message: str = "注册申请已提交，请等待管理员审核"


class RegistrationApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    nickname: str
    status: str
    runtime_enabled: bool
    runtime_status_changed_at: datetime | None
    runtime_status_changed_by_agent_id: int | None
    created_at: datetime
    updated_at: datetime


class RegistrationApplicationListResponse(BaseModel):
    items: list[RegistrationApplicationResponse]
    total: int
    page: int
    page_size: int


class RegistrationApplicationRuntimeUpdate(StrictRequestModel):
    enabled: bool


class LoginRequest(BaseModel):
    phone: str = Field(pattern=r"^1[3-9]\d{9}$")
    password: str = Field(min_length=8, max_length=72)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=8, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def password_complexity(cls, value: str) -> str:
        if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
            raise ValueError("密码至少包含一个字母和一个数字")
        return value

    @model_validator(mode="after")
    def password_must_change(self) -> ChangePasswordRequest:
        if self.current_password == self.new_password:
            raise ValueError("新密码不能与当前密码相同")
        return self


class ResetPasswordRequest(BaseModel):
    phone: str = Field(pattern=r"^1[3-9]\d{9}$")
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def password_complexity(cls, value: str) -> str:
        if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
            raise ValueError("密码至少包含一个字母和一个数字")
        return value


class GenerationModelSettingResponse(BaseModel):
    provider: Literal["qwen", "deepseek"]
    model: str
    model_catalog: dict[str, list[str]]
    api_key_configured: bool
    missing_key_name: str | None = None


class GenerationModelSettingUpdate(BaseModel):
    provider: Literal["qwen", "deepseek"] = "qwen"
    model: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    api_key: str | None = Field(default=None, min_length=8, max_length=500)
    clear_api_key: bool = False
    config_password: SecretStr = Field(min_length=1, max_length=200)


class SystemParameterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: str
    description: str
    updated_at: datetime | None = None


class SystemParameterListResponse(BaseModel):
    items: list[SystemParameterResponse]
    total: int


class SystemParameterUpdate(StrictRequestModel):
    value: str = Field(min_length=1, max_length=20_000)
    config_password: SecretStr = Field(min_length=1, max_length=200)


class PerformanceWeights(StrictRequestModel):
    view: int = Field(ge=0, le=1_000)
    share: int = Field(ge=0, le=1_000)
    like: int = Field(ge=0, le=1_000)
    comment: int = Field(ge=0, le=1_000)
    private_message: int = Field(ge=0, le=1_000)


class PerformanceThresholds(StrictRequestModel):
    view: int = Field(ge=0, le=10_000_000_000)
    share: int = Field(ge=0, le=10_000_000_000)
    like: int = Field(ge=0, le=10_000_000_000)
    comment: int = Field(ge=0, le=10_000_000_000)
    private_message: int = Field(ge=0, le=10_000_000_000)


class PerformanceFormulaResponse(BaseModel):
    weights: PerformanceWeights
    thresholds: PerformanceThresholds
    total_score_threshold: int
    auto_import_enabled: bool


class PerformanceFormulaUpdate(StrictRequestModel):
    weights: PerformanceWeights
    thresholds: PerformanceThresholds
    total_score_threshold: int = Field(ge=0, le=10_000_000_000)
    auto_import_enabled: bool = True
    config_password: SecretStr = Field(min_length=1, max_length=200)


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    nickname: str
    avatar_url: str | None
    plan_type: str
    monthly_quota: int
    used_quota: int
    status: str
    runtime_enabled: bool
    is_admin: bool = False
    role_ready: bool = False
    role_key: str = "custom"
    role_title: str = ""
    role_description: str = ""
    persona_completed_at: datetime | None = None
    created_at: datetime


class AgentUpdateRequest(StrictRequestModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=50)
    avatar_url: str | None = Field(default=None, max_length=500)


class PersonaPositioning(StrictRequestModel):
    identity_labels: list[str] = Field(default_factory=list, max_length=2)
    expertise: str = Field(default="", max_length=200)
    experience_years: int | None = Field(default=None, ge=0, le=80)
    audience: str = Field(default="", max_length=300)


class PersonaProof(StrictRequestModel):
    industry_experience: str = Field(default="", max_length=300)
    service_count: int | None = Field(default=None, ge=0, le=100_000_000)
    achievement: str = Field(default="", max_length=500)
    interview_count: int | None = Field(default=None, ge=0, le=100_000_000)
    title: str = Field(default="", max_length=200)
    confirmed: bool = False


class PersonaStory(StrictRequestModel):
    user_story: str = Field(default="", max_length=1000)
    related_difficulty: str = Field(default="", max_length=500)
    motivation: str = Field(default="", max_length=500)
    mission: str = Field(default="", max_length=500)


class PersonaVoice(StrictRequestModel):
    catchphrases: list[str] = Field(default_factory=list, max_length=5)
    tone: str = Field(default="", max_length=200)
    habits: str = Field(default="", max_length=500)
    forbidden_expressions: list[str] = Field(default_factory=list, max_length=10)
    relationship: str = Field(default="", max_length=200)


class PersonaLocalTrust(StrictRequestModel):
    city: str = Field(default="", max_length=100)
    local_years: int | None = Field(default=None, ge=0, le=100)
    local_cases: str = Field(default="", max_length=500)
    local_topics: str = Field(default="", max_length=500)
    common_questions: str = Field(default="", max_length=500)


class PersonaValues(StrictRequestModel):
    principles: str = Field(default="", max_length=500)
    forbidden_claims: list[str] = Field(default_factory=list, max_length=10)
    promise_policy: str = Field(default="", max_length=500)
    memorable_sentence: str = Field(default="", max_length=300)


class PersonaDraftRequest(StrictRequestModel):
    name: str = Field(min_length=2, max_length=100)
    onboarding_step: int = Field(default=1, ge=1, le=7)
    positioning: PersonaPositioning = Field(default_factory=PersonaPositioning)
    proof: PersonaProof = Field(default_factory=PersonaProof)
    story: PersonaStory = Field(default_factory=PersonaStory)
    voice: PersonaVoice = Field(default_factory=PersonaVoice)
    local_trust: PersonaLocalTrust = Field(default_factory=PersonaLocalTrust)
    values: PersonaValues = Field(default_factory=PersonaValues)


class PersonaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    status: Literal["draft", "active"]
    positioning_json: dict
    proof_json: dict
    story_json: dict
    voice_json: dict
    local_trust_json: dict
    values_json: dict
    compiled_description: str
    version: int
    onboarding_step: int
    activated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PersonaPreviewResponse(BaseModel):
    compiled_description: str
    checklist: dict[str, bool]


class PersonaVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version: int
    snapshot_json: dict
    compiled_description: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: AgentResponse


# general/enterprise/high_frequency_copy/compliance 为平台既有分类；
# pain_point/cognition/trend/case/brand 对应需求文档的五大素材库（按视频类型自动路由检索，见 services/video_materials.py）
KnowledgeBaseCategory = Literal[
    "general",
    "enterprise",
    "high_frequency_copy",
    "compliance",
    "pain_point",
    "cognition",
    "trend",
    "case",
    "brand",
]


class KnowledgeBaseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    scope: Literal["private", "global"] = "private"
    category: KnowledgeBaseCategory = "general"
    is_default: bool = False


class KnowledgeBaseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    category: KnowledgeBaseCategory | None = None
    is_default: bool | None = None


class KnowledgeBaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    status: str
    revision: int = 1
    scope: Literal["private", "global"] = "private"
    category: KnowledgeBaseCategory = "general"
    is_default: bool = False
    inherited: bool = False
    availability_status: Literal["empty", "processing", "ready", "partially_ready", "failed"] = (
        "empty"
    )
    is_selectable: bool = False
    document_count: int = 0
    ready_document_count: int = 0
    processing_document_count: int = 0
    failed_document_count: int = 0
    usable_fragment_count: int = 0
    total_chars: int = 0
    created_at: datetime
    updated_at: datetime


class KnowledgeBaseListResponse(BaseModel):
    items: list[KnowledgeBaseResponse]
    total: int


class ContentPlaybookCreateRequest(StrictRequestModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    industry_key: str = Field(default="general", min_length=1, max_length=50)
    rules_json: dict = Field(min_length=1)
    change_summary: str = Field(default="初始版本", max_length=500)


class ContentPlaybookVersionCreateRequest(StrictRequestModel):
    rules_json: dict = Field(min_length=1)
    change_summary: str = Field(min_length=1, max_length=500)


class ContentPresetCopyRequest(StrictRequestModel):
    name: str = Field(default="先霆教育矩阵日更", min_length=1, max_length=100)


class DefinitionStatusUpdateRequest(StrictRequestModel):
    status: Literal["draft", "active", "inactive", "archived"]


class ContentPlaybookVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    playbook_id: int
    version: int
    rules_json: dict
    change_summary: str
    created_at: datetime


class ContentPlaybookResponse(BaseModel):
    id: int
    name: str
    description: str
    industry_key: str
    preset_key: str | None
    status: str
    latest_version: ContentPlaybookVersionResponse
    created_at: datetime
    updated_at: datetime


class ContentPlaybookListResponse(BaseModel):
    items: list[ContentPlaybookResponse]
    total: int


class MatrixIdentityProfile(StrictRequestModel):
    positioning: str = Field(min_length=1, max_length=500)
    persona: str = Field(min_length=1, max_length=500)
    tone: str = Field(min_length=1, max_length=200)
    audience: str = Field(min_length=1, max_length=500)
    columns: list[str] = Field(min_length=1, max_length=20)
    ctas: list[str] = Field(min_length=1, max_length=20)


class MatrixIdentityCreateRequest(StrictRequestModel):
    name: str = Field(min_length=1, max_length=100)
    platform: Literal["unbound", "douyin", "kuaishou", "wechat"] = "unbound"
    social_account_id: int | None = Field(default=None, ge=1)
    profile: MatrixIdentityProfile


class MatrixIdentityVersionCreateRequest(StrictRequestModel):
    platform: Literal["unbound", "douyin", "kuaishou", "wechat"] = "unbound"
    social_account_id: int | None = Field(default=None, ge=1)
    profile: MatrixIdentityProfile


class MatrixIdentityVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    matrix_identity_id: int
    social_account_id: int | None
    version: int
    name_snapshot: str
    platform: str
    profile_json: dict
    account_snapshot_json: dict
    created_at: datetime


class MatrixIdentityResponse(BaseModel):
    id: int
    name: str
    status: str
    latest_version: MatrixIdentityVersionResponse
    created_at: datetime
    updated_at: datetime


class MatrixIdentityListResponse(BaseModel):
    items: list[MatrixIdentityResponse]
    total: int


class DailyTaskKnowledgeSelectionRequest(StrictRequestModel):
    knowledge_base_id: int = Field(ge=1)
    revision: int = Field(ge=1)


class DailyContentTaskCreateRequest(StrictRequestModel):
    task_date: date
    brief: str = Field(min_length=1, max_length=10_000)
    playbook_version_id: int = Field(ge=1)
    matrix_identity_version_ids: list[int] = Field(min_length=1, max_length=20)
    knowledge_selections: list[DailyTaskKnowledgeSelectionRequest] = Field(
        default_factory=list,
        max_length=20,
    )
    topic_id: int | None = Field(default=None, ge=1)
    input_json: dict = Field(default_factory=dict)
    generation_params_json: dict = Field(default_factory=dict)

    @field_validator("matrix_identity_version_ids")
    @classmethod
    def require_unique_identity_versions(cls, value: list[int]) -> list[int]:
        if any(item < 1 for item in value):
            raise ValueError("Matrix identity version IDs must be positive integers.")
        if len(value) != len(set(value)):
            raise ValueError("Matrix identity version IDs must be unique.")
        return value

    @field_validator("knowledge_selections")
    @classmethod
    def require_unique_knowledge_bases(
        cls,
        value: list[DailyTaskKnowledgeSelectionRequest],
    ) -> list[DailyTaskKnowledgeSelectionRequest]:
        knowledge_base_ids = [item.knowledge_base_id for item in value]
        if len(knowledge_base_ids) != len(set(knowledge_base_ids)):
            raise ValueError("Knowledge base selections must be unique.")
        return value


class DailyContentTaskTargetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    matrix_identity_version_id: int
    ordinal: int
    status: str
    current_step: str | None
    error_summary: str | None
    retry_count: int
    created_at: datetime
    updated_at: datetime


class DailyTaskKnowledgeSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    knowledge_base_name: str
    revision: int
    selected_at: datetime


class DailyContentTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    playbook_version_id: int
    topic_id: int | None
    task_date: date
    brief: str
    status: str
    input_json: dict
    generation_params_json: dict
    checkpoint_json: dict
    current_step: str | None
    error_step: str | None
    error_summary: str | None
    retry_count: int
    targets: list[DailyContentTaskTargetResponse]
    knowledge_snapshots: list[DailyTaskKnowledgeSnapshotResponse]
    citation_state: Literal["not_loaded"] = "not_loaded"
    citations: list[dict] | None = None
    actual_citation_count: int | None = None
    created_at: datetime
    updated_at: datetime


class ContentPackageIdentityProfileSnapshotResponse(BaseModel):
    positioning: str | None = None
    persona: str | None = None
    tone: str | None = None
    audience: str | None = None
    columns: list[str] | None = None
    ctas: list[str] | None = None


class ContentPackageAccountSnapshotResponse(BaseModel):
    platform_nickname: str | None = None
    platform_avatar: str | None = None
    status: str | None = None


class ContentPackageIdentitySnapshotResponse(BaseModel):
    matrix_identity_version_id: int
    matrix_identity_id: int
    version: int
    name_snapshot: str
    platform: str
    profile: ContentPackageIdentityProfileSnapshotResponse
    account: ContentPackageAccountSnapshotResponse
    created_at: datetime


class MarketingContentPackageNodeResponse(BaseModel):
    id: int
    task_id: int
    target_id: int
    target_ordinal: int
    matrix_identity_version_id: int
    playbook_version_id: int
    parent_package_id: int | None
    version: int
    generation_type: str
    rewrite_type: str | None
    status: str
    identity: ContentPackageIdentitySnapshotResponse
    generated_dimensions_state: Literal["not_loaded"] = "not_loaded"
    content_angle: None = None
    opening_hook: None = None
    tone: None = None
    cta: None = None
    created_at: datetime
    confirmed_at: datetime | None


class MarketingContentPackageListResponse(BaseModel):
    items: list[MarketingContentPackageNodeResponse]
    total: int
    page: int
    page_size: int


class ContentCitationResponse(BaseModel):
    id: int
    generation_id: str
    knowledge_base_id: int
    knowledge_base_revision: int
    knowledge_document_id: int
    knowledge_chunk_id: int
    source_label: str
    excerpt: str
    matched_fragment_count: int
    used_fragment_count: int
    created_at: datetime


class MarketingContentPackageDetailResponse(MarketingContentPackageNodeResponse):
    content_json: dict
    generation_params_json: dict
    compliance_json: dict
    similarity_json: dict
    citation_state: Literal["loaded"] = "loaded"
    citations: list[ContentCitationResponse]
    actual_citation_count: int


class MarketingContentPackageConfirmRequest(StrictRequestModel):
    pass


class MarketingContentVideoHandoffIntentResponse(BaseModel):
    handoff_state: Literal["intent_ready"] = "intent_ready"
    persisted: Literal[False] = False
    script_created: Literal[False] = False
    video_task_created: Literal[False] = False
    queued: Literal[False] = False
    generated: Literal[False] = False
    package_id: int
    task_id: int
    topic_id: int
    matrix_identity_version_id: int
    title: str
    body_sections: list[str]
    requires_script_plan: Literal[True] = True


class MarketingContentScriptDraftHandoffRequest(StrictRequestModel):
    pass


class MarketingContentScriptDraftHandoffResponse(BaseModel):
    handoff_state: Literal["script_draft_ready", "script_confirmed_ready"]
    persisted: Literal[True] = True
    requires_script_plan: bool
    video_task_created: Literal[False] = False
    queued: Literal[False] = False
    generated: Literal[False] = False
    package_id: int
    package_version: int
    task_id: int
    topic_id: int
    matrix_identity_version_id: int
    script_id: int
    script_status: Literal["draft", "confirmed"]


class MarketingContentRevisionPreflightRequest(StrictRequestModel):
    revision_type: Literal[
        "condense",
        "stronger_hook",
        "audience_resonance",
        "refresh",
    ]
    instruction: str = Field(min_length=1, max_length=1000)


class MarketingContentRevisionExecuteRequest(StrictRequestModel):
    revision_type: Literal[
        "condense",
        "stronger_hook",
        "audience_resonance",
        "refresh",
    ]
    instruction: str = Field(min_length=1, max_length=1000)
    expected_parent_version: int = Field(ge=1)


class MarketingContentRevisionPreflightResponse(BaseModel):
    validation_state: Literal["preflight_passed"] = "preflight_passed"
    persisted: Literal[False] = False
    queued: Literal[False] = False
    generated: Literal[False] = False
    child_package_id: None = None
    parent_package_id: int
    task_id: int
    matrix_identity_version_id: int
    playbook_version_id: int
    revision_type: Literal[
        "condense",
        "stronger_hook",
        "audience_resonance",
        "refresh",
    ]
    instruction: str
    generation_type: Literal["rewrite"] = "rewrite"
    proposed_status: Literal["draft"] = "draft"


class KnowledgeDocumentCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=2, max_length=100_000)
    source_type: Literal["text", "text_file", "markdown_file", "pdf_file"] = "text"
    source_label: str = Field(default="", max_length=500)


class KnowledgeDocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=2, max_length=100_000)
    source_label: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_change(self) -> KnowledgeDocumentUpdateRequest:
        if self.title is None and self.content is None and self.source_label is None:
            raise ValueError("至少提交一个需要修改的字段")
        return self


class KnowledgeDocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    title: str
    source_type: str
    source_label: str
    status: str
    error_message: str | None
    char_count: int
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentResponse(KnowledgeDocumentSummaryResponse):
    content: str


class KnowledgeDocumentListResponse(BaseModel):
    items: list[KnowledgeDocumentSummaryResponse]
    total: int


class LexiangSpaceResponse(BaseModel):
    space_id: str
    name: str


class LexiangCredentialsTestResponse(BaseModel):
    configured: bool
    token_ok: bool
    spaces_count: int


class LexiangBindingCreateRequest(BaseModel):
    space_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    knowledge_base_id: int | None = None


class LexiangBindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    space_id: str
    space_name: str
    team_id: str
    knowledge_base_id: int
    status: str
    sync_state: str
    last_mode: str
    last_sync_at: datetime | None
    last_success_at: datetime | None
    watermark_at: datetime | None
    last_error: str | None
    stats_json: dict


class LexiangBindingListResponse(BaseModel):
    items: list[LexiangBindingResponse]
    total: int


class LexiangSyncRequest(BaseModel):
    mode: Literal["incremental", "full"] = "incremental"


class LexiangSyncTriggerResponse(BaseModel):
    task_ref: str
    message: str


class TopicCreateRequest(BaseModel):
    raw_input: str = Field(min_length=2, max_length=2000)
    source: Literal["manual", "hotspot", "ai_suggest"] = "manual"
    knowledge_base_ids: list[int] = Field(default_factory=list, max_length=10)

    @field_validator("knowledge_base_ids")
    @classmethod
    def unique_knowledge_bases(cls, value: list[int]) -> list[int]:
        if any(item <= 0 for item in value):
            raise ValueError("知识库编号无效")
        return list(dict.fromkeys(value))


class TopicUpdateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)


class TopicCandidate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    angle: str = Field(min_length=2, max_length=500)


class TopicPerformanceUpdateRequest(BaseModel):
    view_count: int = Field(ge=0, le=10_000_000_000)
    share_count: int = Field(ge=0, le=10_000_000_000)
    like_count: int = Field(ge=0, le=10_000_000_000)
    comment_count: int = Field(ge=0, le=10_000_000_000)
    private_message_count: int = Field(ge=0, le=10_000_000_000)
    conversation_id: int = Field(gt=0)
    message_index: int = Field(ge=0)


class TopicPerformanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    topic_id: int
    conversation_id: int | None
    message_index: int
    copy_snapshot: str
    view_count: int
    share_count: int
    like_count: int
    comment_count: int
    private_message_count: int
    score_x10: int
    weighted_score: float
    qualified: bool
    knowledge_status: str
    knowledge_base_id: int | None
    knowledge_document_id: int | None
    imported_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TopicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source: str
    raw_input: str
    status: str
    # 是否已开工（存在会话或文案）：内容界面据此过滤未使用的每日推荐
    in_use: bool = False
    candidates_json: list[dict]
    knowledge_base_ids_json: list[int] = Field(default_factory=list)
    knowledge_usage_json: dict = Field(default_factory=dict)
    performance: TopicPerformanceResponse | None = None
    created_at: datetime
    updated_at: datetime


class TopicListResponse(BaseModel):
    items: list[TopicResponse]
    total: int
    page: int
    page_size: int


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    generation_type: Literal["chat", "script"] | None = None
    # 按钮显式意图（免打暗号）；不带时仍走口语词库匹配兜底
    intent: Literal["confirm", "regen", "over_budget"] | None = None


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    topic_id: int
    messages_json: list[dict]
    current_script_id: int | None
    created_at: datetime
    updated_at: datetime


class ScriptScene(BaseModel):
    index: int = Field(ge=1)
    duration: int = Field(ge=1, le=180)
    narration: str = Field(min_length=1, max_length=3000)
    visual_description: str = Field(min_length=1, max_length=1000)
    text_overlay: str = Field(max_length=30)


class ScriptPlan(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    total_duration: int = Field(ge=15, le=180)
    target_platform: Literal["douyin", "kuaishou", "wechat"] = "douyin"
    scenes: list[ScriptScene] = Field(min_length=1, max_length=60)
    bgm_suggestion: str = Field(min_length=1, max_length=300)
    hashtags: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_scene_duration(self) -> ScriptPlan:
        scene_total = sum(scene.duration for scene in self.scenes)
        if abs(scene_total - self.total_duration) > 5:
            raise ValueError("分镜时长合计与总时长误差不能超过 5 秒")
        return self


class ScriptSaveRequest(BaseModel):
    topic_id: int
    conversation_id: int
    content: ScriptPlan
    status: Literal["draft", "confirmed"] = "draft"


class ScriptUpdateRequest(BaseModel):
    content: ScriptPlan
    status: Literal["draft", "confirmed"] = "draft"


class ScriptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    topic_id: int
    conversation_id: int
    title: str
    content_json: dict
    total_duration: int
    version: int
    status: str
    created_at: datetime


class ScriptListResponse(BaseModel):
    items: list[ScriptResponse]
    total: int
    page: int
    page_size: int


class VideoTaskCreateRequest(BaseModel):
    script_id: int
    voice_type: Literal["female_warm", "male_deep", "news_anchor", "lively_young"] = "female_warm"
    video_provider: Literal[
        "classic", "seedance_2", "gemini_omni", "happyhorse", "volc_avatar"
    ] = "classic"
    aspect_ratio: Literal["9:16", "16:9"] = "9:16"
    duration: int | None = Field(default=None, ge=3, le=15)
    paid_confirmed: bool = False
    quote_token: str | None = Field(default=None, max_length=4000)
    bgm_path: str | None = Field(default=None, max_length=500)


class VideoQuoteRequest(BaseModel):
    video_provider: Literal[
        "classic", "seedance_2", "gemini_omni", "happyhorse", "volc_avatar"
    ]
    aspect_ratio: Literal["9:16", "16:9"] = "9:16"
    # 上限放宽到 300 秒以覆盖数字人（按文案口播时长计价）；各供应商合法区间由服务端校验
    duration: int = Field(ge=3, le=300)


class VideoQuoteResponse(BaseModel):
    quote_id: str
    provider: str
    model: str
    aspect_ratio: str
    duration: int
    amount_minor: int | None
    currency: str | None
    billing_note: str
    balance_status: str
    balance_note: str
    expires_at: datetime
    quote_token: str | None


class VideoTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    script_id: int
    status: str
    progress: int
    video_url: str | None
    thumbnail_url: str | None
    duration: int | None
    error_msg: str | None
    settings_json: dict
    retry_count: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class VideoTaskListResponse(BaseModel):
    items: list[VideoTaskResponse]
    total: int
    page: int
    page_size: int


class SocialAccountBindRequest(BaseModel):
    platform: Literal["douyin", "kuaishou", "wechat"]


class SocialAccountBindResponse(BaseModel):
    platform: str
    mode: Literal["oauth", "manual"]
    authorization_url: str | None = None
    instructions: str | None = None


class SocialAccountManualRequest(BaseModel):
    platform: Literal["wechat"]
    platform_uid: str = Field(min_length=1, max_length=100)
    platform_nickname: str = Field(min_length=1, max_length=100)


class SocialAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    platform_uid: str
    platform_nickname: str
    platform_avatar: str | None
    scope: str
    auth_mode: str = "oauth"
    login_status: str = "unknown"
    last_login_at: datetime | None = None
    metadata_json: dict
    status: str
    token_expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SocialAccountListResponse(BaseModel):
    items: list[SocialAccountResponse]


class BrowserAccountCreateRequest(BaseModel):
    platform: Literal["douyin", "kuaishou", "wechat", "xiaohongshu"]
    platform_nickname: str = Field(default="", max_length=100)


class BrowserLoginSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    social_account_id: int
    platform: str
    kind: str
    status: str
    qr_updated_at: datetime | None = None
    error_msg: str | None
    result_json: dict
    expires_at: datetime
    finished_at: datetime | None
    created_at: datetime


class PublishCreateRequest(BaseModel):
    video_task_id: int
    platforms: list[Literal["douyin", "kuaishou", "wechat", "xiaohongshu"]] = Field(
        min_length=1,
        max_length=4,
    )
    title: str = Field(min_length=1, max_length=200)
    hashtags: list[str] = Field(default_factory=list, max_length=20)
    scheduled_at: datetime | None = None
    # 多账号扇出：给定则每个账号一条记录（须属于本 agent、status=active、平台匹配）；
    # 为空则沿用旧行为（每平台取最新一个 active 账号）
    account_ids: list[int] | None = Field(default=None, max_length=10)
    # mode="manual"：无视平台能力强制走手动交接（waiting_manual + 交接单），
    # 免绑账号、不投递 Celery；默认 "auto" 保持旧语义
    mode: Literal["auto", "manual"] = "auto"


class PublishRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    video_task_id: int
    social_account_id: int | None
    platform: str
    title: str
    hashtags: str
    status: str
    platform_video_id: str | None
    platform_video_url: str | None
    scheduled_at: datetime | None
    published_at: datetime | None
    error_msg: str | None
    retry_count: int
    metrics_json: dict
    manual_handoff_json: dict
    browser_json: dict = Field(default_factory=dict)
    created_at: datetime


class PublishBatchResponse(BaseModel):
    items: list[PublishRecordResponse]


class PublishListResponse(BaseModel):
    items: list[PublishRecordResponse]
    total: int
    page: int
    page_size: int


class PublishPreferenceResponse(BaseModel):
    # 恒含四个平台码；无偏好行 = 全开
    platforms: dict[str, bool]


class PublishPreferenceUpdate(BaseModel):
    # 提交的即为"纳入一键自动化发布"的平台集合；空列表 = 全关
    platforms: list[Literal["douyin", "kuaishou", "wechat", "xiaohongshu"]] = Field(
        max_length=4,
    )


class PublishOneClickRequest(BaseModel):
    # 不接收 platforms：一键发布的平台集合以服务端偏好为准，防前端状态漂移
    video_task_id: int
    title: str = Field(min_length=1, max_length=200)
    hashtags: list[str] = Field(default_factory=list, max_length=20)
    scheduled_at: datetime | None = None


class PublishSkipItem(BaseModel):
    platform: str
    reason: Literal["unbound", "capability_off"]


class PublishOneClickResponse(BaseModel):
    items: list[PublishRecordResponse]
    skipped: list[PublishSkipItem] = Field(default_factory=list)


class PublishMetricsItem(BaseModel):
    record_id: int
    title: str
    status: str
    published_at: datetime | None = None
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    last_synced_at: str | None = None


class PublishMetricsAccount(BaseModel):
    account_id: int
    platform_nickname: str
    login_status: str
    works: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    # browser 采集节奏（SocialAccount.metadata_json）
    last_collect_at: str | None = None
    next_collect_at: str | None = None
    last_collect_error: str | None = None


class PublishMetricsDm(BaseModel):
    # unread=未读数（抖音/快手只有这个）；chats_30d/msgs_30d=近30天会话/消息数（小红书/视频号）
    kind: str
    value: int
    collected_at: str | None = None


class PublishMetricsPlatform(BaseModel):
    works: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    last_synced_at: str | None = None
    dm: PublishMetricsDm | None = None
    accounts: list[PublishMetricsAccount] = Field(default_factory=list)
    items: list[PublishMetricsItem] = Field(default_factory=list)


class PublishMetricsSummaryResponse(BaseModel):
    days: int
    # 恒含四个平台码（无数据也是全 0），前端直接按平台渲染
    platforms: dict[str, PublishMetricsPlatform]


class TopicPlatformMetricItem(BaseModel):
    record_id: int
    title: str
    status: str
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    last_synced_at: str | None = None


class TopicPlatformMetricRow(BaseModel):
    platform: str
    works: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    last_synced_at: str | None = None
    # 浏览器回采最近一轮的完成时间与失败原因（selector_drift / 登录失效等）。空手而归也要能被
    # 看见：以前失败只写进 metadata_json，前端靠 last_synced_at 是否前进判断完成，于是表现成
    # 「点了刷新转 60 秒然后超时」，用户无从知道是页面结构变了还是没登录。
    collect_at: str | None = None
    collect_error: str | None = None
    items: list[TopicPlatformMetricItem] = Field(default_factory=list)


class TopicPlatformMetricsResponse(BaseModel):
    days: int
    # 只列该话题有已发布/审核中记录的平台
    platforms: list[TopicPlatformMetricRow]


class TopicMetricsRefreshAccount(BaseModel):
    account_id: int
    platform: str
    login_status: str
    # queued=已发起采集；cooldown=冷却中；login_invalid=需重新扫码；unbound=账号已解绑
    gate: Literal["queued", "cooldown", "login_invalid", "unbound"]
    minutes_left: int = 0


class TopicMetricsRefreshResponse(BaseModel):
    accounts: list[TopicMetricsRefreshAccount]
    started: int


class CommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    publish_record_id: int
    platform: str
    platform_comment_id: str
    platform_user_id: str
    platform_user_name: str
    platform_user_avatar: str | None
    content: str
    reply_status: str
    reply_content: str | None
    sentiment: str
    created_at: datetime
    synced_at: datetime


class CommentListResponse(BaseModel):
    items: list[CommentResponse]
    total: int
    page: int
    page_size: int


class CommentReplyRequest(BaseModel):
    content: str = Field(min_length=1, max_length=500)


class CommentBatchReplyRequest(BaseModel):
    comment_ids: list[int] = Field(min_length=1, max_length=50)
    content: str = Field(min_length=1, max_length=500)


class ReplySuggestionsResponse(BaseModel):
    suggestions: list[str]
    provider_mode: Literal["mock", "live"]


class DirectMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    social_account_id: int
    platform: str
    platform_user_id: str
    platform_user_name: str
    direction: str
    content: str
    is_read: bool
    created_at: datetime


class MessageThreadResponse(BaseModel):
    platform: str
    social_account_id: int
    platform_user_id: str
    platform_user_name: str
    unread_count: int
    last_message: str
    last_message_at: datetime


class MessageThreadListResponse(BaseModel):
    items: list[MessageThreadResponse]


class MessageConversationResponse(BaseModel):
    items: list[DirectMessageResponse]


class DirectMessageSendRequest(BaseModel):
    social_account_id: int
    content: str = Field(min_length=1, max_length=1000)


class DashboardOverview(BaseModel):
    range: Literal["today", "7d", "30d"]
    videos_total: int
    publishes_total: int
    views_total: int
    interactions_total: int
    pending_comments: int
    monthly_quota: int
    used_quota: int
    data_mode: Literal["live", "empty"]


class PlatformStatsItem(BaseModel):
    platform: str
    publishes: int
    views: int
    interactions: int


class PlatformStatsResponse(BaseModel):
    items: list[PlatformStatsItem]
    data_mode: Literal["live", "empty"]


class UsageItem(BaseModel):
    type: str
    count: int
    cost_tokens: int


class UsageResponse(BaseModel):
    items: list[UsageItem]
    monthly_quota: int
    used_quota: int


class MetricValues(BaseModel):
    views: int
    likes: int
    comments: int
    shares: int


class PublishMetricItem(BaseModel):
    record_id: int
    title: str
    platform: str
    platform_video_url: str | None = None
    status: str
    published_at: datetime | None = None
    last_synced_at: datetime | None = None
    has_error: bool = False
    snapshot_count: int = 0
    latest: MetricValues
    delta: MetricValues | None = None


class PublishMetricListResponse(BaseModel):
    items: list[PublishMetricItem]
    total: int
    page: int
    page_size: int
    data_mode: Literal["live", "empty"]


class MetricTrendPoint(BaseModel):
    captured_at: datetime
    source: str
    views: int
    likes: int
    comments: int
    shares: int


class MetricTrendResponse(BaseModel):
    record_id: int
    title: str
    platform: str
    platform_video_url: str | None = None
    status: str
    published_at: datetime | None = None
    last_synced_at: datetime | None = None
    snapshot_total: int
    range: Literal["today", "7d", "30d", "all"]
    items: list[MetricTrendPoint]


class MaterialImportResponse(BaseModel):
    document_id: int
    knowledge_base_id: int
    created: bool


class RouteStageResponse(BaseModel):
    key: Literal["topic", "script", "video", "publish", "interaction"]
    label: str
    state: Literal["completed", "current", "waiting", "blocked", "skipped"]
    status_text: str


class AttentionTaskResponse(BaseModel):
    id: str
    title: str
    stage: str
    state: Literal["current", "waiting", "blocked", "completed"]
    status_text: str
    route: str


class DailyTopicItemResponse(BaseModel):
    topic_id: int
    title: str
    angle: str = ""
    status: str
    published: bool = False


class DailyTopicsResponse(BaseModel):
    date: str
    weekday: int
    video_type: str
    goal: str
    generated: bool
    items: list[DailyTopicItemResponse] = Field(default_factory=list)


class WorkspaceSummaryResponse(BaseModel):
    route_stages: list[RouteStageResponse]
    attention_tasks: list[AttentionTaskResponse]
    latest_topic: TopicResponse | None = None
    is_first_use: bool
    daily_topics: DailyTopicsResponse | None = None
