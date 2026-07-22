"""One implementation per policy operation, called by every route that
needs it — this is the fix for v1's duplicated policy-CRUD defect
(`services/policy_service.py` vs `routes/dashboard.py:create_policy_ui()`
independently reimplementing the same feature with different column sets
and scoping behavior). See ARCHITECTURE.md §5/§10. Whatever calls into
policies — the JSON API now, the dashboard later — goes through these
functions and nothing else.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import PolicyRuleMode, PolicyScope
from src.models.policy import Policy
from src.models.policy_assignment import PolicyAssignment
from src.repositories import (
    device_repository,
    policy_assignment_repository,
    policy_repository,
    policy_rule_repository,
)

# The fixed set of compliance checks from CLAUDE.md's core feature list.
# Validated here at creation time rather than as a DB-level enum, since the
# agent-side check registry (a separate slice) is what actually implements
# them — see PolicyRule model docstring.
KNOWN_CHECK_TYPES = frozenset(
    {
        "disk_encryption_enabled",
        "firewall_enabled",
        "rdp_disabled",
        "auto_updates_enabled",
        "patch_management",
        "antivirus_running",
        "blacklisted_software",
        "password_policy",
        "screen_lock",
    }
)


class PolicyError(Exception):
    """Any reason a policy operation must be rejected."""


class PolicyNotFoundError(PolicyError):
    pass


async def create_policy(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    name: str,
    description: str | None,
    scope: PolicyScope,
    group_id: uuid.UUID | None,
    rules: list[dict],
) -> Policy:
    for rule in rules:
        check_type = rule["check_type"]
        if check_type not in KNOWN_CHECK_TYPES:
            raise PolicyError(f"unknown check_type: {check_type}")
        if rule["mode"] not in (PolicyRuleMode.ASSESS, PolicyRuleMode.ENFORCE):
            raise PolicyError(f"unknown mode: {rule['mode']}")

    policy = await policy_repository.create(
        session,
        tenant_id=tenant_id,
        name=name,
        description=description,
        scope=scope,
        group_id=group_id,
    )
    for rule in rules:
        await policy_rule_repository.create(
            session,
            policy_id=policy.policy_id,
            check_type=rule["check_type"],
            mode=rule["mode"],
            parameters=rule.get("parameters"),
        )
    await session.commit()

    # Rules were added directly via the repository, not through
    # `policy.rules.append(...)`, so the in-memory collection on `policy`
    # doesn't reflect them yet — re-fetch so callers (including the route
    # response) see the rules that were just created.
    refreshed = await policy_repository.get_by_id(session, policy.policy_id, tenant_id)
    assert refreshed is not None
    return refreshed


async def get_policy(
    session: AsyncSession, policy_id: uuid.UUID, tenant_id: uuid.UUID
) -> Policy | None:
    return await policy_repository.get_by_id(session, policy_id, tenant_id)


async def list_policies(session: AsyncSession, tenant_id: uuid.UUID) -> list[Policy]:
    return await policy_repository.list_for_tenant(session, tenant_id)


async def assign_policy(
    session: AsyncSession, *, tenant_id: uuid.UUID, policy_id: uuid.UUID, device_id: uuid.UUID
) -> PolicyAssignment:
    policy = await policy_repository.get_by_id(session, policy_id, tenant_id)
    if policy is None:
        raise PolicyNotFoundError("policy not found")

    # Tenant-scoped lookup — an admin can't assign their policy to a
    # device outside their own tenant, same mechanism as Phase 2's device
    # isolation (device_repository.get_by_id filters by tenant_id).
    device = await device_repository.get_by_id(session, device_id, tenant_id)
    if device is None:
        raise PolicyError("device not found")

    existing = await policy_assignment_repository.get(session, policy_id, device_id)
    if existing is not None:
        return existing

    assignment = await policy_assignment_repository.create(
        session, policy_id=policy_id, device_id=device_id
    )
    await session.commit()
    return assignment
