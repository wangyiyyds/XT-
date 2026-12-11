from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session as ORMSession, mapped_column, relationship

from app.database import Base
from app.services.content_marketing_contract import (
    ClaimRiskLevel,
    ClaimVerificationStatus,
    ContentContractViolation,
    ContentPackageStatus,
    ContractErrorCode,
    DailyTaskStatus,
    DefinitionStatus,
    GenerationType,
    IdempotencyAction,
    IdempotencyStatus,
    RewriteType,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


PK_TYPE = BigInteger().with_variant(Integer, "sqlite")
JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


def enum_check_values(enum_type: type) -> str:
    return ", ".join(f"'{item.value}'" for item in enum_type)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class Agent(TimestampMixin, Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    nickname: Mapped[str] = mapped_column(String(50), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    plan_type: Mapped[str] = mapped_column(String(20), default="free", nullable=False)
    monthly_quota: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    used_quota: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True, nullable=False)
    runtime_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, index=True, nullable=False
    )
    runtime_status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    runtime_status_changed_by_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    auth_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    role_key: Mapped[str] = mapped_column(String(50), default="custom", nullable=False)
    role_title: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    role_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    persona_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def role_ready(self) -> bool:
        """Content generation requires an activated persona for every account."""
        return self.persona_completed_at is not None

    topics: Mapped[list[Topic]] = relationship(back_populates="agent")
    knowledge_bases: Mapped[list[KnowledgeBase]] = relationship(back_populates="agent")


class AgentPersona(TimestampMixin, Base):
    __tablename__ = "agent_personas"
    __table_args__ = (
        UniqueConstraint("agent_id", name="uq_agent_persona_agent"),
        CheckConstraint("version >= 0", name="ck_agent_persona_version_non_negative"),
        CheckConstraint(
            "onboarding_step BETWEEN 1 AND 7",
            name="ck_agent_persona_onboarding_step",
        ),
        CheckConstraint("status IN ('draft', 'active')", name="ck_agent_persona_status"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), default="我的创作角色", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    positioning_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    proof_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    story_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    voice_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    local_trust_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )
    values_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    compiled_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    onboarding_step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentPersonaVersion(Base):
    __tablename__ = "agent_persona_versions"
    __table_args__ = (
        UniqueConstraint("persona_id", "version", name="uq_agent_persona_version"),
        CheckConstraint("version >= 1", name="ck_agent_persona_version_positive"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    persona_id: Mapped[int] = mapped_column(
        ForeignKey("agent_personas.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, nullable=False)
    compiled_description: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class GenerationModelSetting(TimestampMixin, Base):
    __tablename__ = "generation_model_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(30), default="qwen", nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    qwen_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    deepseek_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )


class SystemParameter(TimestampMixin, Base):
    __tablename__ = "system_parameters"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    updated_by_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )


class VerificationCode(Base):
    __tablename__ = "verification_codes"
    __table_args__ = (Index("ix_verification_codes_phone_purpose", "phone", "purpose"),)

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), default="register", nullable=False)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    jti_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SocialAccount(Base):
    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("agent_id", "platform", "platform_uid", name="uq_social_account_owner"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    platform_uid: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_nickname: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_avatar: Mapped[str | None] = mapped_column(String(500))
    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scope: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # oauth=官方开放平台 token；manual=人工交接（老微信账号）；browser=浏览器扫码登录态（profile 目录）
    auth_mode: Mapped[str] = mapped_column(
        String(20), default="oauth", index=True, nullable=False
    )
    # browser 账号专用：unknown|pending_scan|valid|expired|blocked
    login_status: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class BrowserLoginSession(TimestampMixin, Base):
    """浏览器扫码登录会话：子进程持续截 QR 图，前端轮询本表状态直到终态。"""

    __tablename__ = "browser_login_sessions"
    __table_args__ = (
        Index("ix_browser_login_sessions_account_status", "social_account_id", "status"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    social_account_id: Mapped[int] = mapped_column(
        ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    # login=扫码绑定；recheck=登录态检测（无 QR）
    kind: Mapped[str] = mapped_column(String(16), default="login", nullable=False)
    # waiting_scan|scanned|success|expired|failed|cancelled
    status: Mapped[str] = mapped_column(String(20), default="waiting_scan", index=True, nullable=False)
    # 服务端工作目录内 qr.png 路径——仅鉴权接口读取，不进 /media 静态挂载
    qr_path: Mapped[str | None] = mapped_column(String(500))
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    error_msg: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeBase(TimestampMixin, Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (UniqueConstraint("agent_id", "name", name="uq_knowledge_base_agent_name"),)

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    scope: Mapped[str] = mapped_column(String(20), default="private", index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(30), default="general", index=True, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    agent: Mapped[Agent] = relationship(back_populates="knowledge_bases")
    documents: Mapped[list[KnowledgeDocument]] = relationship(
        back_populates="knowledge_base",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class KnowledgeDocument(TimestampMixin, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        Index("ix_knowledge_documents_owner_base", "agent_id", "knowledge_base_id"),
        UniqueConstraint("external_source", "external_id", name="uq_knowledge_documents_external"),
        Index(
            "ix_knowledge_documents_external",
            "knowledge_base_id",
            "external_source",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), default="text", nullable=False)
    source_label: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ready", index=True, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 外部数据源（腾讯乐享）同步标识；平台自建文档固定 external_source=""、external_id=NULL
    # （NULL 不参与唯一约束，手工文档不会互相撞 uq_knowledge_documents_external）
    external_source: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    external_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="documents")
    chunks: Mapped[list[KnowledgeChunk]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint(
            "knowledge_document_id",
            "chunk_index",
            name="uq_knowledge_document_chunk_index",
        ),
        Index("ix_knowledge_chunks_owner_base", "agent_id", "knowledge_base_id"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    knowledge_document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)

    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")


class LexiangSource(TimestampMixin, Base):
    """腾讯乐享知识库(space)与平台知识库的绑定关系及同步游标。"""

    __tablename__ = "lexiang_sources"
    __table_args__ = (UniqueConstraint("space_id", name="uq_lexiang_sources_space_id"),)

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    space_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    team_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    space_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_by_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="active", index=True, nullable=False)
    # sync_state=running 即同步乐观锁：原子 UPDATE 抢占，beat 定时与手动触发互斥
    sync_state: Mapped[str] = mapped_column(String(20), default="idle", index=True, nullable=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_mode: Mapped[str] = mapped_column(String(20), default="incremental", nullable=False)
    watermark_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    stats_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )

    knowledge_base: Mapped[KnowledgeBase] = relationship()


class Topic(TimestampMixin, Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="manual", nullable=False)
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    candidates_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON_TYPE, default=list, nullable=False
    )
    knowledge_base_ids_json: Mapped[list[int]] = mapped_column(
        JSON_TYPE, default=list, nullable=False
    )
    knowledge_usage_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )
    task_date: Mapped[date | None] = mapped_column(Date, index=True, nullable=True)
    video_type: Mapped[str | None] = mapped_column(String(50), nullable=True)

    agent: Mapped[Agent] = relationship(back_populates="topics")
    conversations: Mapped[list[Conversation]] = relationship(back_populates="topic")
    scripts: Mapped[list[Script]] = relationship(back_populates="topic")
    performance: Mapped[TopicPerformance | None] = relationship(
        back_populates="topic",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
        lazy="selectin",
    )


class DailyTopicClaim(TimestampMixin, Base):
    """当日生成占位锁：定时批与页面懒生成并发时，只允许一方真正出题。"""

    __tablename__ = "daily_topic_claims"
    __table_args__ = (
        UniqueConstraint("agent_id", "task_date", name="uq_daily_topic_claims_agent_date"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    task_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    topic_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    messages_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON_TYPE, default=list, nullable=False
    )
    current_script_id: Mapped[int | None] = mapped_column(
        ForeignKey("scripts.id", ondelete="SET NULL", use_alter=True), nullable=True
    )

    topic: Mapped[Topic] = relationship(back_populates="conversations")
    scripts: Mapped[list[Script]] = relationship(
        back_populates="conversation",
        foreign_keys="Script.conversation_id",
    )


class TopicPerformance(TimestampMixin, Base):
    __tablename__ = "topic_performances"
    __table_args__ = (
        UniqueConstraint("topic_id", name="uq_topic_performance_topic"),
        CheckConstraint(
            "view_count >= 0 AND share_count >= 0 AND like_count >= 0 "
            "AND comment_count >= 0 AND private_message_count >= 0 AND score_x10 >= 0",
            name="ck_topic_performance_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    message_index: Mapped[int] = mapped_column(Integer, nullable=False)
    copy_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    view_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    share_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    like_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    comment_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    private_message_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    score_x10: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    qualified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    knowledge_status: Mapped[str] = mapped_column(
        String(30), default="not_qualified", index=True, nullable=False
    )
    knowledge_base_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="SET NULL"), index=True
    )
    knowledge_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="SET NULL"), unique=True
    )
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    topic: Mapped[Topic] = relationship(back_populates="performance")

    @property
    def weighted_score(self) -> float:
        return self.score_x10 / 10

class Script(Base):
    __tablename__ = "scripts"
    __table_args__ = (
        UniqueConstraint("conversation_id", "version", name="uq_script_conversation_version"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, nullable=False)
    total_duration: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    topic: Mapped[Topic] = relationship(back_populates="scripts")
    conversation: Mapped[Conversation] = relationship(
        back_populates="scripts",
        foreign_keys=[conversation_id],
    )


class ContentPlaybook(TimestampMixin, Base):
    __tablename__ = "content_playbooks"
    __table_args__ = (
        UniqueConstraint("agent_id", "name", name="uq_content_playbook_agent_name"),
        UniqueConstraint("id", "agent_id", name="uq_content_playbook_id_agent"),
        CheckConstraint(
            f"status IN ({enum_check_values(DefinitionStatus)})",
            name="ck_content_playbook_status",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    industry_key: Mapped[str] = mapped_column(String(50), default="general", nullable=False)
    preset_key: Mapped[str | None] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(
        String(20), default=DefinitionStatus.DRAFT.value, index=True, nullable=False
    )


class ContentPlaybookVersion(Base):
    __tablename__ = "content_playbook_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["playbook_id", "agent_id"],
            ["content_playbooks.id", "content_playbooks.agent_id"],
            ondelete="CASCADE",
            name="fk_playbook_version_owner",
        ),
        UniqueConstraint("playbook_id", "version", name="uq_content_playbook_version"),
        UniqueConstraint("id", "agent_id", name="uq_content_playbook_version_id_agent"),
        CheckConstraint("version >= 1", name="ck_content_playbook_version_positive"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    playbook_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    rules_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, nullable=False)
    change_summary: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class MatrixIdentity(TimestampMixin, Base):
    __tablename__ = "matrix_identities"
    __table_args__ = (
        UniqueConstraint("agent_id", "name", name="uq_matrix_identity_agent_name"),
        UniqueConstraint("id", "agent_id", name="uq_matrix_identity_id_agent"),
        CheckConstraint(
            f"status IN ({enum_check_values(DefinitionStatus)})",
            name="ck_matrix_identity_status",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=DefinitionStatus.DRAFT.value, index=True, nullable=False
    )


class MatrixIdentityVersion(Base):
    __tablename__ = "matrix_identity_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["matrix_identity_id", "agent_id"],
            ["matrix_identities.id", "matrix_identities.agent_id"],
            ondelete="CASCADE",
            name="fk_matrix_identity_version_owner",
        ),
        UniqueConstraint("matrix_identity_id", "version", name="uq_matrix_identity_version"),
        UniqueConstraint("id", "agent_id", name="uq_matrix_identity_version_id_agent"),
        CheckConstraint("version >= 1", name="ck_matrix_identity_version_positive"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    matrix_identity_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    social_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("social_accounts.id", ondelete="SET NULL"), index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    platform: Mapped[str] = mapped_column(String(20), default="unbound", nullable=False)
    profile_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, nullable=False)
    account_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DailyContentTask(TimestampMixin, Base):
    __tablename__ = "daily_content_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["playbook_version_id", "agent_id"],
            ["content_playbook_versions.id", "content_playbook_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_daily_content_task_playbook_owner",
        ),
        UniqueConstraint("id", "agent_id", name="uq_daily_content_task_id_agent"),
        CheckConstraint(
            f"status IN ({enum_check_values(DailyTaskStatus)})",
            name="ck_daily_content_task_status",
        ),
        CheckConstraint("retry_count >= 0", name="ck_daily_content_task_retry_count"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    playbook_version_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    topic_id: Mapped[int | None] = mapped_column(
        ForeignKey("topics.id", ondelete="SET NULL"), index=True
    )
    task_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    brief: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=DailyTaskStatus.DRAFT.value, index=True, nullable=False
    )
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    generation_params_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )
    checkpoint_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(50))
    error_step: Mapped[str | None] = mapped_column(String(50))
    error_summary: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DailyContentTaskTarget(Base):
    __tablename__ = "daily_content_task_targets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_daily_content_task_target_task_owner",
        ),
        ForeignKeyConstraint(
            ["matrix_identity_version_id", "agent_id"],
            ["matrix_identity_versions.id", "matrix_identity_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_daily_content_task_target_identity_owner",
        ),
        UniqueConstraint(
            "task_id",
            "matrix_identity_version_id",
            name="uq_daily_content_task_identity",
        ),
        UniqueConstraint("id", "agent_id", name="uq_daily_content_task_target_id_agent"),
        CheckConstraint(
            f"status IN ({enum_check_values(DailyTaskStatus)})",
            name="ck_daily_content_task_target_status",
        ),
        CheckConstraint("retry_count >= 0", name="ck_daily_content_task_target_retry_count"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    matrix_identity_version_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=DailyTaskStatus.QUEUED.value, index=True, nullable=False
    )
    current_step: Mapped[str | None] = mapped_column(String(50))
    error_summary: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class DailyTaskKnowledgeSnapshot(Base):
    __tablename__ = "daily_task_knowledge_snapshots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_daily_task_knowledge_snapshot_owner",
        ),
        UniqueConstraint(
            "task_id",
            "knowledge_base_id",
            "revision",
            name="uq_daily_task_knowledge_revision",
        ),
        CheckConstraint("revision >= 1", name="ck_daily_task_knowledge_revision_positive"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    knowledge_base_id: Mapped[int] = mapped_column(PK_TYPE, nullable=False)
    knowledge_base_name: Mapped[str] = mapped_column(String(100), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    selected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class MarketingContentPackage(Base):
    __tablename__ = "marketing_content_packages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_marketing_content_package_task_owner",
        ),
        ForeignKeyConstraint(
            ["matrix_identity_version_id", "agent_id"],
            ["matrix_identity_versions.id", "matrix_identity_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_marketing_content_package_identity_owner",
        ),
        ForeignKeyConstraint(
            ["playbook_version_id", "agent_id"],
            ["content_playbook_versions.id", "content_playbook_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_marketing_content_package_playbook_owner",
        ),
        ForeignKeyConstraint(
            ["parent_package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="RESTRICT",
            name="fk_marketing_content_package_parent_owner",
        ),
        UniqueConstraint(
            "task_id",
            "matrix_identity_version_id",
            "version",
            name="uq_marketing_content_package_version",
        ),
        UniqueConstraint("id", "agent_id", name="uq_marketing_content_package_id_agent"),
        CheckConstraint("version >= 1", name="ck_marketing_content_package_version"),
        CheckConstraint(
            f"generation_type IN ({enum_check_values(GenerationType)})",
            name="ck_marketing_content_package_generation_type",
        ),
        CheckConstraint(
            f"rewrite_type IS NULL OR rewrite_type IN ({enum_check_values(RewriteType)})",
            name="ck_marketing_content_package_rewrite_type",
        ),
        CheckConstraint(
            f"status IN ({enum_check_values(ContentPackageStatus)})",
            name="ck_marketing_content_package_status",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    task_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    matrix_identity_version_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    playbook_version_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    parent_package_id: Mapped[int | None] = mapped_column(PK_TYPE, index=True)
    script_id: Mapped[int | None] = mapped_column(
        ForeignKey("scripts.id", ondelete="SET NULL"), index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    generation_type: Mapped[str] = mapped_column(String(20), nullable=False)
    rewrite_type: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(
        String(30), default=ContentPackageStatus.DRAFT.value, index=True, nullable=False
    )
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, nullable=False)
    generation_params_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )
    compliance_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    similarity_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContentCitation(Base):
    __tablename__ = "content_citations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="CASCADE",
            name="fk_content_citation_package_owner",
        ),
        UniqueConstraint(
            "package_id",
            "generation_id",
            "knowledge_chunk_id",
            name="uq_content_citation_retrieval_chunk",
        ),
        CheckConstraint("used_fragment_count >= 1", name="ck_content_citation_used_positive"),
        CheckConstraint(
            "matched_fragment_count >= used_fragment_count",
            name="ck_content_citation_matched_used",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    package_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    generation_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    knowledge_base_id: Mapped[int] = mapped_column(PK_TYPE, nullable=False)
    knowledge_base_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    knowledge_document_id: Mapped[int] = mapped_column(PK_TYPE, nullable=False)
    knowledge_chunk_id: Mapped[int] = mapped_column(PK_TYPE, nullable=False)
    source_label: Mapped[str] = mapped_column(String(500), nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    matched_fragment_count: Mapped[int] = mapped_column(Integer, nullable=False)
    used_fragment_count: Mapped[int] = mapped_column(Integer, nullable=False)
    retrieval_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ContentClaimEvidence(TimestampMixin, Base):
    __tablename__ = "content_claim_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="CASCADE",
            name="fk_content_claim_evidence_package_owner",
        ),
        UniqueConstraint("package_id", "claim_key", name="uq_content_package_claim"),
        CheckConstraint(
            f"risk_level IN ({enum_check_values(ClaimRiskLevel)})",
            name="ck_content_claim_risk_level",
        ),
        CheckConstraint(
            f"verification_status IN ({enum_check_values(ClaimVerificationStatus)})",
            name="ck_content_claim_verification_status",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    package_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    claim_key: Mapped[str] = mapped_column(String(100), nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(30), default=ClaimVerificationStatus.PENDING.value, nullable=False
    )
    is_blocking: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContentRotationRecord(Base):
    __tablename__ = "content_rotation_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="CASCADE",
            name="fk_content_rotation_package_owner",
        ),
        ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_content_rotation_task_owner",
        ),
        ForeignKeyConstraint(
            ["matrix_identity_version_id", "agent_id"],
            ["matrix_identity_versions.id", "matrix_identity_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_content_rotation_identity_owner",
        ),
        UniqueConstraint("package_id", name="uq_content_rotation_package"),
        CheckConstraint(
            "similarity_score_minor BETWEEN 0 AND 10000",
            name="ck_content_rotation_similarity_score",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    package_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    task_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    matrix_identity_version_id: Mapped[int] = mapped_column(PK_TYPE, index=True, nullable=False)
    task_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    topic_fingerprint: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    angle_key: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    hook_key: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    cta_key: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    column_key: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    case_archetype: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    title_structure: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    similarity_score_minor: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ContentIdempotencyRecord(TimestampMixin, Base):
    __tablename__ = "content_idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "agent_id",
            "action",
            "idempotency_key",
            name="uq_content_idempotency_scope",
        ),
        CheckConstraint(
            f"action IN ({enum_check_values(IdempotencyAction)})",
            name="ck_content_idempotency_action",
        ),
        CheckConstraint(
            f"status IN ({enum_check_values(IdempotencyStatus)})",
            name="ck_content_idempotency_status",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=IdempotencyStatus.IN_PROGRESS.value, nullable=False
    )
    resource_type: Mapped[str | None] = mapped_column(String(50))
    resource_id: Mapped[int | None] = mapped_column(PK_TYPE)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)


@event.listens_for(ContentPlaybookVersion, "before_update")
@event.listens_for(ContentPlaybookVersion, "before_delete")
@event.listens_for(MatrixIdentityVersion, "before_update")
@event.listens_for(MatrixIdentityVersion, "before_delete")
def reject_version_mutation(mapper, connection, target) -> None:
    raise ContentContractViolation(
        ContractErrorCode.IMMUTABLE_VERSION,
        f"{target.__class__.__name__} rows are immutable; create a new version.",
    )


@event.listens_for(ORMSession, "do_orm_execute")
def reject_bulk_version_mutation(execute_state) -> None:
    if not (execute_state.is_update or execute_state.is_delete):
        return
    table = getattr(execute_state.statement, "table", None)
    if table is not None and table.name in {
        ContentPlaybookVersion.__tablename__,
        MatrixIdentityVersion.__tablename__,
    }:
        raise ContentContractViolation(
            ContractErrorCode.IMMUTABLE_VERSION,
            "Version rows cannot be changed with bulk statements; create a new version.",
        )


class VideoTask(Base):
    __tablename__ = "video_tasks"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    script_id: Mapped[int] = mapped_column(
        ForeignKey("scripts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    video_url: Mapped[str | None] = mapped_column(String(500))
    thumbnail_url: Mapped[str | None] = mapped_column(String(500))
    duration: Mapped[int | None] = mapped_column(Integer)
    error_msg: Mapped[str | None] = mapped_column(Text)
    celery_task_id: Mapped[str | None] = mapped_column(String(100))
    video_object_key: Mapped[str | None] = mapped_column(String(500))
    thumbnail_object_key: Mapped[str | None] = mapped_column(String(500))
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PublishRecord(Base):
    __tablename__ = "publish_records"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    video_task_id: Mapped[int] = mapped_column(
        ForeignKey("video_tasks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    social_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("social_accounts.id", ondelete="SET NULL"), index=True
    )
    platform: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    hashtags: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    platform_video_id: Mapped[str | None] = mapped_column(String(100))
    platform_video_url: Mapped[str | None] = mapped_column(String(500))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_msg: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    manual_handoff_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_TYPE, default=dict, nullable=False
    )
    # browser 发布诊断：{error_kind, failure_screenshot, job_dir, finished_at, duration_s, ...}
    browser_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


PUBLISH_PLATFORM_CODES = ("douyin", "kuaishou", "wechat", "xiaohongshu")


class PublishPreference(TimestampMixin, Base):
    """一键自动化发布的 per-agent 平台开关。无行 = 四平台全开（默认在读取端，不做回填）。"""

    __tablename__ = "publish_preferences"
    __table_args__ = (
        UniqueConstraint("agent_id", name="uq_publish_preference_agent"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    # {"douyin": true, "kuaishou": true, "wechat": false, "xiaohongshu": true}
    platforms_json: Mapped[dict[str, bool]] = mapped_column(JSON_TYPE, default=dict, nullable=False)


class PublishMetricSnapshot(Base):
    __tablename__ = "publish_metric_snapshots"
    __table_args__ = (
        CheckConstraint(
            "views >= 0 AND likes >= 0 AND comments >= 0 AND shares >= 0",
            name="ck_metric_snapshot_non_negative",
        ),
        Index("ix_metric_snapshots_publish_record_id", "publish_record_id"),
        Index("ix_metric_snapshots_agent_id", "agent_id"),
        Index("ix_metric_snapshots_record_captured", "publish_record_id", "captured_at"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    publish_record_id: Mapped[int] = mapped_column(
        ForeignKey("publish_records.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    views: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    likes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    comments: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    shares: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(10), default="sync", nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (
        UniqueConstraint("platform", "platform_comment_id", name="uq_platform_comment"),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    publish_record_id: Mapped[int] = mapped_column(
        ForeignKey("publish_records.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    platform_comment_id: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_user_id: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_user_name: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_user_avatar: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("comments.id", ondelete="SET NULL"))
    is_reply: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reply_status: Mapped[str] = mapped_column(
        String(20), default="pending", index=True, nullable=False
    )
    reply_content: Mapped[str | None] = mapped_column(Text)
    sentiment: Mapped[str] = mapped_column(String(20), default="neutral", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DirectMessage(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint(
            "social_account_id",
            "platform_message_id",
            name="uq_social_account_message",
        ),
    )

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    social_account_id: Mapped[int] = mapped_column(
        ForeignKey("social_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    platform_user_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    platform_user_name: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_message_id: Mapped[str | None] = mapped_column(String(100))
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UsageLog(Base):
    __tablename__ = "usage_logs"

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    type: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    cost_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("platform", "event_id", name="uq_platform_webhook_event"),)

    id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    event_id: Mapped[str] = mapped_column(String(200), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
