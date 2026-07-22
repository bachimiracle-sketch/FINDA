import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import PolicyRuleMode
from src.models.policy_rule import PolicyRule


async def create(
    session: AsyncSession,
    *,
    policy_id: uuid.UUID,
    check_type: str,
    mode: PolicyRuleMode,
    parameters: dict | None,
) -> PolicyRule:
    rule = PolicyRule(policy_id=policy_id, check_type=check_type, mode=mode, parameters=parameters)
    session.add(rule)
    await session.flush()
    return rule
