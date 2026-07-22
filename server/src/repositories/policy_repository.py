import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.models.enums import PolicyScope
from src.models.policy import Policy


async def get_by_id(
    session: AsyncSession, policy_id: uuid.UUID, tenant_id: uuid.UUID
) -> Policy | None:
    result = await session.execute(
        select(Policy)
        .options(selectinload(Policy.rules))
        .where(Policy.policy_id == policy_id, Policy.tenant_id == tenant_id)
    )
    return result.scalar_one_or_none()


async def list_for_tenant(session: AsyncSession, tenant_id: uuid.UUID) -> list[Policy]:
    result = await session.execute(
        select(Policy).options(selectinload(Policy.rules)).where(Policy.tenant_id == tenant_id)
    )
    return list(result.scalars().all())


async def create(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    name: str,
    description: str | None,
    scope: PolicyScope,
    group_id: uuid.UUID | None,
) -> Policy:
    policy = Policy(
        tenant_id=tenant_id, name=name, description=description, scope=scope, group_id=group_id
    )
    session.add(policy)
    await session.flush()
    return policy
