import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.policy_assignment import PolicyAssignment


async def get(
    session: AsyncSession, policy_id: uuid.UUID, device_id: uuid.UUID
) -> PolicyAssignment | None:
    result = await session.execute(
        select(PolicyAssignment).where(
            PolicyAssignment.policy_id == policy_id, PolicyAssignment.device_id == device_id
        )
    )
    return result.scalar_one_or_none()


async def create(
    session: AsyncSession, *, policy_id: uuid.UUID, device_id: uuid.UUID
) -> PolicyAssignment:
    assignment = PolicyAssignment(policy_id=policy_id, device_id=device_id)
    session.add(assignment)
    await session.flush()
    return assignment
