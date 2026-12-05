from __future__ import annotations

from copy import deepcopy
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ContentPlaybook,
    ContentPlaybookVersion,
    MatrixIdentity,
    MatrixIdentityVersion,
    SocialAccount,
)
from app.services.content_marketing_contract import (
    DefinitionStatus,
    assert_definition_transition,
    validate_client_payload,
)


class DefinitionReferenceError(ValueError):
    def __init__(self, message: str, *, not_found: bool = False):
        super().__init__(message)
        self.not_found = not_found


XIANTING_EDUCATION_RULES: dict[str, Any] = {
    "contract_version": 1,
    "preset_key": "xianting_education",
    "content_objective": "围绕职教与AI就业主题生成可核验、可改稿的短视频内容包",
    "output_fields": [
        "cover_copy",
        "titles",
        "short_script",
        "long_script",
        "pinned_comment",
        "hashtags",
        "next_episode_teaser",
    ],
    "rotation_dimensions": [
        "angle",
        "hook",
        "cta",
        "column",
        "case_archetype",
        "title_structure",
    ],
    "evidence_policy": {
        "unsupported_claim_action": "block",
        "evidence_required_claim_types": [
            "salary",
            "employment_rate",
            "job_guarantee",
            "job_count",
            "success_case",
            "limited_quota",
            "time_sensitive_offer",
        ],
        "selected_knowledge_is_not_citation": True,
    },
    "writing_rules": {
        "avoid_absolute_promises": True,
        "keep_platform_account_differences": True,
        "preserve_sources_on_rewrite": True,
    },
}


async def get_owned_playbook(
    db: AsyncSession, *, playbook_id: int, agent_id: int
) -> ContentPlaybook | None:
    return await db.scalar(
        select(ContentPlaybook).where(
            ContentPlaybook.id == playbook_id,
            ContentPlaybook.agent_id == agent_id,
        )
    )


async def list_owned_playbooks(db: AsyncSession, *, agent_id: int) -> list[ContentPlaybook]:
    return list(
        (
            await db.scalars(
                select(ContentPlaybook)
                .where(ContentPlaybook.agent_id == agent_id)
                .order_by(ContentPlaybook.updated_at.desc(), ContentPlaybook.id.desc())
            )
        ).all()
    )


async def get_latest_playbook_version(
    db: AsyncSession, *, playbook_id: int, agent_id: int
) -> ContentPlaybookVersion | None:
    return await db.scalar(
        select(ContentPlaybookVersion)
        .where(
            ContentPlaybookVersion.playbook_id == playbook_id,
            ContentPlaybookVersion.agent_id == agent_id,
        )
        .order_by(ContentPlaybookVersion.version.desc())
        .limit(1)
    )


async def list_playbook_versions(
    db: AsyncSession, *, playbook_id: int, agent_id: int
) -> list[ContentPlaybookVersion]:
    return list(
        (
            await db.scalars(
                select(ContentPlaybookVersion)
                .where(
                    ContentPlaybookVersion.playbook_id == playbook_id,
                    ContentPlaybookVersion.agent_id == agent_id,
                )
                .order_by(ContentPlaybookVersion.version.desc())
            )
        ).all()
    )


async def get_owned_playbook_version(
    db: AsyncSession, *, playbook_id: int, version_id: int, agent_id: int
) -> ContentPlaybookVersion | None:
    return await db.scalar(
        select(ContentPlaybookVersion).where(
            ContentPlaybookVersion.id == version_id,
            ContentPlaybookVersion.playbook_id == playbook_id,
            ContentPlaybookVersion.agent_id == agent_id,
        )
    )


async def create_playbook(
    db: AsyncSession,
    *,
    agent_id: int,
    name: str,
    description: str,
    industry_key: str,
    rules_json: dict[str, Any],
    change_summary: str,
    preset_key: str | None = None,
) -> tuple[ContentPlaybook, ContentPlaybookVersion]:
    validate_client_payload(rules_json)
    playbook = ContentPlaybook(
        agent_id=agent_id,
        name=name.strip(),
        description=description.strip(),
        industry_key=industry_key.strip(),
        preset_key=preset_key,
        status=DefinitionStatus.DRAFT.value,
    )
    db.add(playbook)
    await db.flush()
    version = ContentPlaybookVersion(
        playbook_id=playbook.id,
        agent_id=agent_id,
        version=1,
        rules_json=deepcopy(rules_json),
        change_summary=change_summary.strip(),
    )
    db.add(version)
    await db.flush()
    return playbook, version


async def create_xianting_playbook_copy(
    db: AsyncSession, *, agent_id: int, name: str
) -> tuple[ContentPlaybook, ContentPlaybookVersion]:
    return await create_playbook(
        db,
        agent_id=agent_id,
        name=name,
        description="职教与AI就业内容创作规则草稿；启用前请补充并核验本账号真实资料。",
        industry_key="vocational_ai_employment",
        rules_json=XIANTING_EDUCATION_RULES,
        change_summary="复制先霆教育预设草稿",
        preset_key="xianting_education",
    )


async def create_playbook_version(
    db: AsyncSession,
    *,
    playbook: ContentPlaybook,
    rules_json: dict[str, Any],
    change_summary: str,
) -> ContentPlaybookVersion:
    if playbook.status == DefinitionStatus.ARCHIVED.value:
        raise DefinitionReferenceError("已归档规则不能新增版本")
    validate_client_payload(rules_json)
    latest_version = (
        await db.scalar(
            select(func.max(ContentPlaybookVersion.version)).where(
                ContentPlaybookVersion.playbook_id == playbook.id,
                ContentPlaybookVersion.agent_id == playbook.agent_id,
            )
        )
        or 0
    )
    version = ContentPlaybookVersion(
        playbook_id=playbook.id,
        agent_id=playbook.agent_id,
        version=latest_version + 1,
        rules_json=deepcopy(rules_json),
        change_summary=change_summary.strip(),
    )
    db.add(version)
    await db.flush()
    return version


async def get_owned_identity(
    db: AsyncSession, *, identity_id: int, agent_id: int
) -> MatrixIdentity | None:
    return await db.scalar(
        select(MatrixIdentity).where(
            MatrixIdentity.id == identity_id,
            MatrixIdentity.agent_id == agent_id,
        )
    )


async def list_owned_identities(db: AsyncSession, *, agent_id: int) -> list[MatrixIdentity]:
    return list(
        (
            await db.scalars(
                select(MatrixIdentity)
                .where(MatrixIdentity.agent_id == agent_id)
                .order_by(MatrixIdentity.updated_at.desc(), MatrixIdentity.id.desc())
            )
        ).all()
    )


async def get_latest_identity_version(
    db: AsyncSession, *, identity_id: int, agent_id: int
) -> MatrixIdentityVersion | None:
    return await db.scalar(
        select(MatrixIdentityVersion)
        .where(
            MatrixIdentityVersion.matrix_identity_id == identity_id,
            MatrixIdentityVersion.agent_id == agent_id,
        )
        .order_by(MatrixIdentityVersion.version.desc())
        .limit(1)
    )


async def list_identity_versions(
    db: AsyncSession, *, identity_id: int, agent_id: int
) -> list[MatrixIdentityVersion]:
    return list(
        (
            await db.scalars(
                select(MatrixIdentityVersion)
                .where(
                    MatrixIdentityVersion.matrix_identity_id == identity_id,
                    MatrixIdentityVersion.agent_id == agent_id,
                )
                .order_by(MatrixIdentityVersion.version.desc())
            )
        ).all()
    )


async def get_owned_identity_version(
    db: AsyncSession, *, identity_id: int, version_id: int, agent_id: int
) -> MatrixIdentityVersion | None:
    return await db.scalar(
        select(MatrixIdentityVersion).where(
            MatrixIdentityVersion.id == version_id,
            MatrixIdentityVersion.matrix_identity_id == identity_id,
            MatrixIdentityVersion.agent_id == agent_id,
        )
    )


async def validate_social_account_reference(
    db: AsyncSession,
    *,
    agent_id: int,
    platform: str,
    social_account_id: int | None,
) -> SocialAccount | None:
    if social_account_id is None:
        if platform != "unbound":
            raise DefinitionReferenceError("选择平台时必须关联当前代理的平台账号")
        return None
    account = await db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == social_account_id,
            SocialAccount.agent_id == agent_id,
        )
    )
    if account is None:
        raise DefinitionReferenceError("关联平台账号不存在", not_found=True)
    if platform != account.platform:
        raise DefinitionReferenceError("矩阵身份平台与关联账号平台不一致")
    return account


def social_account_snapshot(account: SocialAccount | None) -> dict[str, Any]:
    if account is None:
        return {}
    return {
        "social_account_id": account.id,
        "platform": account.platform,
        "platform_uid": account.platform_uid,
        "platform_nickname": account.platform_nickname,
        "platform_avatar": account.platform_avatar,
        "status": account.status,
    }


async def create_identity(
    db: AsyncSession,
    *,
    agent_id: int,
    name: str,
    platform: str,
    social_account_id: int | None,
    profile_json: dict[str, Any],
) -> tuple[MatrixIdentity, MatrixIdentityVersion]:
    account = await validate_social_account_reference(
        db,
        agent_id=agent_id,
        platform=platform,
        social_account_id=social_account_id,
    )
    identity = MatrixIdentity(
        agent_id=agent_id,
        name=name.strip(),
        status=DefinitionStatus.DRAFT.value,
    )
    db.add(identity)
    await db.flush()
    version = MatrixIdentityVersion(
        matrix_identity_id=identity.id,
        agent_id=agent_id,
        social_account_id=account.id if account else None,
        version=1,
        name_snapshot=identity.name,
        platform=platform,
        profile_json=deepcopy(profile_json),
        account_snapshot_json=social_account_snapshot(account),
    )
    db.add(version)
    await db.flush()
    return identity, version


async def create_identity_version(
    db: AsyncSession,
    *,
    identity: MatrixIdentity,
    platform: str,
    social_account_id: int | None,
    profile_json: dict[str, Any],
) -> MatrixIdentityVersion:
    if identity.status == DefinitionStatus.ARCHIVED.value:
        raise DefinitionReferenceError("已归档矩阵身份不能新增版本")
    account = await validate_social_account_reference(
        db,
        agent_id=identity.agent_id,
        platform=platform,
        social_account_id=social_account_id,
    )
    latest_version = (
        await db.scalar(
            select(func.max(MatrixIdentityVersion.version)).where(
                MatrixIdentityVersion.matrix_identity_id == identity.id,
                MatrixIdentityVersion.agent_id == identity.agent_id,
            )
        )
        or 0
    )
    version = MatrixIdentityVersion(
        matrix_identity_id=identity.id,
        agent_id=identity.agent_id,
        social_account_id=account.id if account else None,
        version=latest_version + 1,
        name_snapshot=identity.name,
        platform=platform,
        profile_json=deepcopy(profile_json),
        account_snapshot_json=social_account_snapshot(account),
    )
    db.add(version)
    await db.flush()
    return version


def update_definition_status(
    definition: ContentPlaybook | MatrixIdentity, target_status: str
) -> None:
    assert_definition_transition(definition.status, target_status)
    definition.status = target_status
