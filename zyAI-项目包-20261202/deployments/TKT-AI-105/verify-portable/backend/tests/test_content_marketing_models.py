import uuid

import pytest
from sqlalchemy import update

from app.database import SessionLocal
from app.models import (
    Agent,
    ContentPlaybook,
    ContentPlaybookVersion,
    MatrixIdentity,
    MatrixIdentityVersion,
)
from app.services.content_marketing_contract import (
    ContentContractViolation,
    ContractErrorCode,
)


@pytest.mark.asyncio
async def test_playbook_version_row_is_immutable():
    async with SessionLocal() as session:
        agent = Agent(
            phone=f"19{uuid.uuid4().int % 10**9:09d}",
            password_hash="test",
            nickname="矩阵契约测试",
        )
        session.add(agent)
        await session.flush()

        playbook = ContentPlaybook(
            agent_id=agent.id,
            name=f"规则-{uuid.uuid4().hex}",
            description="",
            industry_key="general",
        )
        session.add(playbook)
        await session.flush()

        version = ContentPlaybookVersion(
            playbook_id=playbook.id,
            agent_id=agent.id,
            version=1,
            rules_json={"contract_version": 1},
            change_summary="初始版本",
        )
        session.add(version)
        await session.commit()

        version.change_summary = "不允许覆盖历史版本"
        with pytest.raises(ContentContractViolation) as error:
            await session.commit()
        await session.rollback()

    assert error.value.code == ContractErrorCode.IMMUTABLE_VERSION


@pytest.mark.asyncio
async def test_matrix_identity_version_row_is_immutable():
    async with SessionLocal() as session:
        agent = Agent(
            phone=f"18{uuid.uuid4().int % 10**9:09d}",
            password_hash="test",
            nickname="身份版本测试",
        )
        session.add(agent)
        await session.flush()

        identity = MatrixIdentity(
            agent_id=agent.id,
            name=f"身份-{uuid.uuid4().hex}",
        )
        session.add(identity)
        await session.flush()

        version = MatrixIdentityVersion(
            matrix_identity_id=identity.id,
            agent_id=agent.id,
            version=1,
            name_snapshot=identity.name,
            platform="unbound",
            profile_json={"tone": "professional"},
        )
        session.add(version)
        await session.commit()

        version.profile_json = {"tone": "changed"}
        with pytest.raises(ContentContractViolation) as error:
            await session.commit()
        await session.rollback()

    assert error.value.code == ContractErrorCode.IMMUTABLE_VERSION


@pytest.mark.asyncio
async def test_bulk_update_cannot_bypass_playbook_version_immutability():
    async with SessionLocal() as session:
        with pytest.raises(ContentContractViolation) as error:
            await session.execute(
                update(ContentPlaybookVersion).values(change_summary="批量覆盖历史")
            )

    assert error.value.code == ContractErrorCode.IMMUTABLE_VERSION
