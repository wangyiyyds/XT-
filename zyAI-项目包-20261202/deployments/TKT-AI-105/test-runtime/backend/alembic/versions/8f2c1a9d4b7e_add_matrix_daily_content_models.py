"""add matrix daily content models

Revision ID: 8f2c1a9d4b7e
Revises: 4a7d6e3c921b
Create Date: 2026-07-29 21:30:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "8f2c1a9d4b7e"
down_revision: Union[str, None] = "4a7d6e3c921b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PK_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
JSON_TYPE = sa.JSON().with_variant(
    postgresql.JSONB(astext_type=sa.Text()),
    "postgresql",
)

DEFINITION_STATUSES = "'draft', 'active', 'inactive', 'archived'"
TASK_STATUSES = "'draft', 'queued', 'running', 'partial', 'succeeded', 'failed', 'cancelled'"
PACKAGE_STATUSES = (
    "'draft', 'evidence_required', 'compliance_blocked', 'ready_for_review', 'confirmed'"
)
GENERATION_TYPES = "'original', 'matrix_variant', 'rewrite'"
REWRITE_TYPES = "'condense', 'stronger_hook', 'audience_resonance', 'refresh'"
CLAIM_RISK_LEVELS = "'low', 'medium', 'high', 'critical'"
CLAIM_VERIFICATION_STATUSES = "'pending', 'verified', 'rejected', 'manual_confirmed'"
IDEMPOTENCY_ACTIONS = (
    "'create_task', 'execute_task', 'retry_task', 'rewrite_package', "
    "'create_matrix_variants', 'convert_to_script'"
)
IDEMPOTENCY_STATUSES = "'in_progress', 'completed', 'failed'"


def timestamp_columns(*, updated: bool = False) -> list[sa.Column]:
    columns = [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        )
    ]
    if updated:
        columns.append(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
    return columns


def upgrade() -> None:
    op.add_column(
        "knowledge_bases",
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
    )

    op.create_table(
        "content_playbooks",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column(
            "industry_key",
            sa.String(length=50),
            server_default="general",
            nullable=False,
        ),
        sa.Column("preset_key", sa.String(length=100), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="draft",
            nullable=False,
        ),
        *timestamp_columns(updated=True),
        sa.CheckConstraint(
            f"status IN ({DEFINITION_STATUSES})",
            name="ck_content_playbook_status",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "name", name="uq_content_playbook_agent_name"),
        sa.UniqueConstraint("id", "agent_id", name="uq_content_playbook_id_agent"),
    )
    op.create_index("ix_content_playbooks_agent_id", "content_playbooks", ["agent_id"])
    op.create_index("ix_content_playbooks_preset_key", "content_playbooks", ["preset_key"])
    op.create_index("ix_content_playbooks_status", "content_playbooks", ["status"])

    op.create_table(
        "content_playbook_versions",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("playbook_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("rules_json", JSON_TYPE, nullable=False),
        sa.Column("change_summary", sa.String(length=500), server_default="", nullable=False),
        *timestamp_columns(),
        sa.CheckConstraint("version >= 1", name="ck_content_playbook_version_positive"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["playbook_id", "agent_id"],
            ["content_playbooks.id", "content_playbooks.agent_id"],
            ondelete="CASCADE",
            name="fk_playbook_version_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("playbook_id", "version", name="uq_content_playbook_version"),
        sa.UniqueConstraint("id", "agent_id", name="uq_content_playbook_version_id_agent"),
    )
    op.create_index(
        "ix_content_playbook_versions_agent_id",
        "content_playbook_versions",
        ["agent_id"],
    )
    op.create_index(
        "ix_content_playbook_versions_playbook_id",
        "content_playbook_versions",
        ["playbook_id"],
    )

    op.create_table(
        "matrix_identities",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="draft",
            nullable=False,
        ),
        *timestamp_columns(updated=True),
        sa.CheckConstraint(
            f"status IN ({DEFINITION_STATUSES})",
            name="ck_matrix_identity_status",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "name", name="uq_matrix_identity_agent_name"),
        sa.UniqueConstraint("id", "agent_id", name="uq_matrix_identity_id_agent"),
    )
    op.create_index("ix_matrix_identities_agent_id", "matrix_identities", ["agent_id"])
    op.create_index("ix_matrix_identities_status", "matrix_identities", ["status"])

    op.create_table(
        "matrix_identity_versions",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("matrix_identity_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("social_account_id", PK_TYPE, nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name_snapshot", sa.String(length=100), nullable=False),
        sa.Column(
            "platform",
            sa.String(length=20),
            server_default="unbound",
            nullable=False,
        ),
        sa.Column("profile_json", JSON_TYPE, nullable=False),
        sa.Column(
            "account_snapshot_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        *timestamp_columns(),
        sa.CheckConstraint("version >= 1", name="ck_matrix_identity_version_positive"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["matrix_identity_id", "agent_id"],
            ["matrix_identities.id", "matrix_identities.agent_id"],
            ondelete="CASCADE",
            name="fk_matrix_identity_version_owner",
        ),
        sa.ForeignKeyConstraint(["social_account_id"], ["social_accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("matrix_identity_id", "version", name="uq_matrix_identity_version"),
        sa.UniqueConstraint("id", "agent_id", name="uq_matrix_identity_version_id_agent"),
    )
    op.create_index(
        "ix_matrix_identity_versions_agent_id",
        "matrix_identity_versions",
        ["agent_id"],
    )
    op.create_index(
        "ix_matrix_identity_versions_matrix_identity_id",
        "matrix_identity_versions",
        ["matrix_identity_id"],
    )
    op.create_index(
        "ix_matrix_identity_versions_social_account_id",
        "matrix_identity_versions",
        ["social_account_id"],
    )

    op.create_table(
        "daily_content_tasks",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("playbook_version_id", PK_TYPE, nullable=False),
        sa.Column("topic_id", PK_TYPE, nullable=True),
        sa.Column("task_date", sa.Date(), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("input_json", JSON_TYPE, server_default=sa.text("'{}'"), nullable=False),
        sa.Column(
            "generation_params_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "checkpoint_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("current_step", sa.String(length=50), nullable=True),
        sa.Column("error_step", sa.String(length=50), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        *timestamp_columns(updated=True),
        sa.CheckConstraint(f"status IN ({TASK_STATUSES})", name="ck_daily_content_task_status"),
        sa.CheckConstraint("retry_count >= 0", name="ck_daily_content_task_retry_count"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["playbook_version_id", "agent_id"],
            ["content_playbook_versions.id", "content_playbook_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_daily_content_task_playbook_owner",
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "agent_id", name="uq_daily_content_task_id_agent"),
    )
    op.create_index("ix_daily_content_tasks_agent_id", "daily_content_tasks", ["agent_id"])
    op.create_index(
        "ix_daily_content_tasks_playbook_version_id",
        "daily_content_tasks",
        ["playbook_version_id"],
    )
    op.create_index("ix_daily_content_tasks_status", "daily_content_tasks", ["status"])
    op.create_index("ix_daily_content_tasks_task_date", "daily_content_tasks", ["task_date"])
    op.create_index("ix_daily_content_tasks_topic_id", "daily_content_tasks", ["topic_id"])

    op.create_table(
        "daily_content_task_targets",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("task_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("matrix_identity_version_id", PK_TYPE, nullable=False),
        sa.Column("ordinal", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("current_step", sa.String(length=50), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        *timestamp_columns(updated=True),
        sa.CheckConstraint(
            f"status IN ({TASK_STATUSES})",
            name="ck_daily_content_task_target_status",
        ),
        sa.CheckConstraint("retry_count >= 0", name="ck_daily_content_task_target_retry_count"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_daily_content_task_target_task_owner",
        ),
        sa.ForeignKeyConstraint(
            ["matrix_identity_version_id", "agent_id"],
            ["matrix_identity_versions.id", "matrix_identity_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_daily_content_task_target_identity_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "task_id",
            "matrix_identity_version_id",
            name="uq_daily_content_task_identity",
        ),
        sa.UniqueConstraint("id", "agent_id", name="uq_daily_content_task_target_id_agent"),
    )
    op.create_index(
        "ix_daily_content_task_targets_agent_id",
        "daily_content_task_targets",
        ["agent_id"],
    )
    op.create_index(
        "ix_daily_content_task_targets_matrix_identity_version_id",
        "daily_content_task_targets",
        ["matrix_identity_version_id"],
    )
    op.create_index(
        "ix_daily_content_task_targets_status",
        "daily_content_task_targets",
        ["status"],
    )
    op.create_index(
        "ix_daily_content_task_targets_task_id",
        "daily_content_task_targets",
        ["task_id"],
    )

    op.create_table(
        "daily_task_knowledge_snapshots",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("task_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("knowledge_base_id", PK_TYPE, nullable=False),
        sa.Column("knowledge_base_name", sa.String(length=100), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "selected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("revision >= 1", name="ck_daily_task_knowledge_revision_positive"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_daily_task_knowledge_snapshot_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "task_id",
            "knowledge_base_id",
            "revision",
            name="uq_daily_task_knowledge_revision",
        ),
    )
    op.create_index(
        "ix_daily_task_knowledge_snapshots_agent_id",
        "daily_task_knowledge_snapshots",
        ["agent_id"],
    )
    op.create_index(
        "ix_daily_task_knowledge_snapshots_task_id",
        "daily_task_knowledge_snapshots",
        ["task_id"],
    )

    op.create_table(
        "marketing_content_packages",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("task_id", PK_TYPE, nullable=False),
        sa.Column("matrix_identity_version_id", PK_TYPE, nullable=False),
        sa.Column("playbook_version_id", PK_TYPE, nullable=False),
        sa.Column("parent_package_id", PK_TYPE, nullable=True),
        sa.Column("script_id", PK_TYPE, nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("generation_type", sa.String(length=20), nullable=False),
        sa.Column("rewrite_type", sa.String(length=30), nullable=True),
        sa.Column("status", sa.String(length=30), server_default="draft", nullable=False),
        sa.Column("content_json", JSON_TYPE, nullable=False),
        sa.Column(
            "generation_params_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "compliance_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "similarity_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("version >= 1", name="ck_marketing_content_package_version"),
        sa.CheckConstraint(
            f"generation_type IN ({GENERATION_TYPES})",
            name="ck_marketing_content_package_generation_type",
        ),
        sa.CheckConstraint(
            f"rewrite_type IS NULL OR rewrite_type IN ({REWRITE_TYPES})",
            name="ck_marketing_content_package_rewrite_type",
        ),
        sa.CheckConstraint(
            f"status IN ({PACKAGE_STATUSES})",
            name="ck_marketing_content_package_status",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["matrix_identity_version_id", "agent_id"],
            ["matrix_identity_versions.id", "matrix_identity_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_marketing_content_package_identity_owner",
        ),
        sa.ForeignKeyConstraint(
            ["parent_package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="RESTRICT",
            name="fk_marketing_content_package_parent_owner",
        ),
        sa.ForeignKeyConstraint(
            ["playbook_version_id", "agent_id"],
            ["content_playbook_versions.id", "content_playbook_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_marketing_content_package_playbook_owner",
        ),
        sa.ForeignKeyConstraint(["script_id"], ["scripts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_marketing_content_package_task_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "task_id",
            "matrix_identity_version_id",
            "version",
            name="uq_marketing_content_package_version",
        ),
        sa.UniqueConstraint("id", "agent_id", name="uq_marketing_content_package_id_agent"),
    )
    for name, columns in (
        ("agent_id", ["agent_id"]),
        ("matrix_identity_version_id", ["matrix_identity_version_id"]),
        ("parent_package_id", ["parent_package_id"]),
        ("playbook_version_id", ["playbook_version_id"]),
        ("script_id", ["script_id"]),
        ("status", ["status"]),
        ("task_id", ["task_id"]),
    ):
        op.create_index(
            f"ix_marketing_content_packages_{name}",
            "marketing_content_packages",
            columns,
        )

    op.create_table(
        "content_citations",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("package_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("generation_id", sa.String(length=100), nullable=False),
        sa.Column("knowledge_base_id", PK_TYPE, nullable=False),
        sa.Column("knowledge_base_revision", sa.Integer(), nullable=False),
        sa.Column("knowledge_document_id", PK_TYPE, nullable=False),
        sa.Column("knowledge_chunk_id", PK_TYPE, nullable=False),
        sa.Column("source_label", sa.String(length=500), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("matched_fragment_count", sa.Integer(), nullable=False),
        sa.Column("used_fragment_count", sa.Integer(), nullable=False),
        sa.Column(
            "retrieval_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        *timestamp_columns(),
        sa.CheckConstraint("used_fragment_count >= 1", name="ck_content_citation_used_positive"),
        sa.CheckConstraint(
            "matched_fragment_count >= used_fragment_count",
            name="ck_content_citation_matched_used",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="CASCADE",
            name="fk_content_citation_package_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "package_id",
            "generation_id",
            "knowledge_chunk_id",
            name="uq_content_citation_retrieval_chunk",
        ),
    )
    op.create_index("ix_content_citations_agent_id", "content_citations", ["agent_id"])
    op.create_index("ix_content_citations_generation_id", "content_citations", ["generation_id"])
    op.create_index("ix_content_citations_package_id", "content_citations", ["package_id"])

    op.create_table(
        "content_claim_evidence",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("package_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("claim_key", sa.String(length=100), nullable=False),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column(
            "verification_status",
            sa.String(length=30),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("is_blocking", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "evidence_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        *timestamp_columns(updated=True),
        sa.CheckConstraint(
            f"risk_level IN ({CLAIM_RISK_LEVELS})",
            name="ck_content_claim_risk_level",
        ),
        sa.CheckConstraint(
            f"verification_status IN ({CLAIM_VERIFICATION_STATUSES})",
            name="ck_content_claim_verification_status",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="CASCADE",
            name="fk_content_claim_evidence_package_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("package_id", "claim_key", name="uq_content_package_claim"),
    )
    op.create_index(
        "ix_content_claim_evidence_agent_id",
        "content_claim_evidence",
        ["agent_id"],
    )
    op.create_index(
        "ix_content_claim_evidence_package_id",
        "content_claim_evidence",
        ["package_id"],
    )

    op.create_table(
        "content_rotation_records",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("package_id", PK_TYPE, nullable=False),
        sa.Column("task_id", PK_TYPE, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("matrix_identity_version_id", PK_TYPE, nullable=False),
        sa.Column("task_date", sa.Date(), nullable=False),
        sa.Column("topic_fingerprint", sa.String(length=128), nullable=False),
        sa.Column("angle_key", sa.String(length=100), server_default="", nullable=False),
        sa.Column("hook_key", sa.String(length=100), server_default="", nullable=False),
        sa.Column("cta_key", sa.String(length=100), server_default="", nullable=False),
        sa.Column("column_key", sa.String(length=100), server_default="", nullable=False),
        sa.Column("case_archetype", sa.String(length=100), server_default="", nullable=False),
        sa.Column(
            "title_structure",
            sa.String(length=100),
            server_default="",
            nullable=False,
        ),
        sa.Column(
            "similarity_score_minor",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "requires_manual_review",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        *timestamp_columns(),
        sa.CheckConstraint(
            "similarity_score_minor BETWEEN 0 AND 10000",
            name="ck_content_rotation_similarity_score",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["matrix_identity_version_id", "agent_id"],
            ["matrix_identity_versions.id", "matrix_identity_versions.agent_id"],
            ondelete="RESTRICT",
            name="fk_content_rotation_identity_owner",
        ),
        sa.ForeignKeyConstraint(
            ["package_id", "agent_id"],
            ["marketing_content_packages.id", "marketing_content_packages.agent_id"],
            ondelete="CASCADE",
            name="fk_content_rotation_package_owner",
        ),
        sa.ForeignKeyConstraint(
            ["task_id", "agent_id"],
            ["daily_content_tasks.id", "daily_content_tasks.agent_id"],
            ondelete="CASCADE",
            name="fk_content_rotation_task_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("package_id", name="uq_content_rotation_package"),
    )
    for name, columns in (
        ("agent_id", ["agent_id"]),
        ("matrix_identity_version_id", ["matrix_identity_version_id"]),
        ("package_id", ["package_id"]),
        ("task_date", ["task_date"]),
        ("task_id", ["task_id"]),
        ("topic_fingerprint", ["topic_fingerprint"]),
    ):
        op.create_index(
            f"ix_content_rotation_records_{name}",
            "content_rotation_records",
            columns,
        )

    op.create_table(
        "content_idempotency_records",
        sa.Column("id", PK_TYPE, autoincrement=True, nullable=False),
        sa.Column("agent_id", PK_TYPE, nullable=False),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=128), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="in_progress",
            nullable=False,
        ),
        sa.Column("resource_type", sa.String(length=50), nullable=True),
        sa.Column("resource_id", PK_TYPE, nullable=True),
        sa.Column(
            "response_json",
            JSON_TYPE,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        *timestamp_columns(updated=True),
        sa.CheckConstraint(
            f"action IN ({IDEMPOTENCY_ACTIONS})",
            name="ck_content_idempotency_action",
        ),
        sa.CheckConstraint(
            f"status IN ({IDEMPOTENCY_STATUSES})",
            name="ck_content_idempotency_status",
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "agent_id",
            "action",
            "idempotency_key",
            name="uq_content_idempotency_scope",
        ),
    )
    op.create_index(
        "ix_content_idempotency_records_agent_id",
        "content_idempotency_records",
        ["agent_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_content_idempotency_records_agent_id",
        table_name="content_idempotency_records",
    )
    op.drop_table("content_idempotency_records")

    for name in (
        "topic_fingerprint",
        "task_id",
        "task_date",
        "package_id",
        "matrix_identity_version_id",
        "agent_id",
    ):
        op.drop_index(
            f"ix_content_rotation_records_{name}",
            table_name="content_rotation_records",
        )
    op.drop_table("content_rotation_records")

    op.drop_index(
        "ix_content_claim_evidence_package_id",
        table_name="content_claim_evidence",
    )
    op.drop_index(
        "ix_content_claim_evidence_agent_id",
        table_name="content_claim_evidence",
    )
    op.drop_table("content_claim_evidence")

    op.drop_index("ix_content_citations_package_id", table_name="content_citations")
    op.drop_index("ix_content_citations_generation_id", table_name="content_citations")
    op.drop_index("ix_content_citations_agent_id", table_name="content_citations")
    op.drop_table("content_citations")

    for name in (
        "task_id",
        "status",
        "script_id",
        "playbook_version_id",
        "parent_package_id",
        "matrix_identity_version_id",
        "agent_id",
    ):
        op.drop_index(
            f"ix_marketing_content_packages_{name}",
            table_name="marketing_content_packages",
        )
    op.drop_table("marketing_content_packages")

    op.drop_index(
        "ix_daily_task_knowledge_snapshots_task_id",
        table_name="daily_task_knowledge_snapshots",
    )
    op.drop_index(
        "ix_daily_task_knowledge_snapshots_agent_id",
        table_name="daily_task_knowledge_snapshots",
    )
    op.drop_table("daily_task_knowledge_snapshots")

    op.drop_index(
        "ix_daily_content_task_targets_task_id",
        table_name="daily_content_task_targets",
    )
    op.drop_index(
        "ix_daily_content_task_targets_status",
        table_name="daily_content_task_targets",
    )
    op.drop_index(
        "ix_daily_content_task_targets_matrix_identity_version_id",
        table_name="daily_content_task_targets",
    )
    op.drop_index(
        "ix_daily_content_task_targets_agent_id",
        table_name="daily_content_task_targets",
    )
    op.drop_table("daily_content_task_targets")

    op.drop_index("ix_daily_content_tasks_topic_id", table_name="daily_content_tasks")
    op.drop_index("ix_daily_content_tasks_task_date", table_name="daily_content_tasks")
    op.drop_index("ix_daily_content_tasks_status", table_name="daily_content_tasks")
    op.drop_index(
        "ix_daily_content_tasks_playbook_version_id",
        table_name="daily_content_tasks",
    )
    op.drop_index("ix_daily_content_tasks_agent_id", table_name="daily_content_tasks")
    op.drop_table("daily_content_tasks")

    op.drop_index(
        "ix_matrix_identity_versions_social_account_id",
        table_name="matrix_identity_versions",
    )
    op.drop_index(
        "ix_matrix_identity_versions_matrix_identity_id",
        table_name="matrix_identity_versions",
    )
    op.drop_index(
        "ix_matrix_identity_versions_agent_id",
        table_name="matrix_identity_versions",
    )
    op.drop_table("matrix_identity_versions")

    op.drop_index("ix_matrix_identities_status", table_name="matrix_identities")
    op.drop_index("ix_matrix_identities_agent_id", table_name="matrix_identities")
    op.drop_table("matrix_identities")

    op.drop_index(
        "ix_content_playbook_versions_playbook_id",
        table_name="content_playbook_versions",
    )
    op.drop_index(
        "ix_content_playbook_versions_agent_id",
        table_name="content_playbook_versions",
    )
    op.drop_table("content_playbook_versions")

    op.drop_index("ix_content_playbooks_status", table_name="content_playbooks")
    op.drop_index("ix_content_playbooks_preset_key", table_name="content_playbooks")
    op.drop_index("ix_content_playbooks_agent_id", table_name="content_playbooks")
    op.drop_table("content_playbooks")

    op.drop_column("knowledge_bases", "revision")
