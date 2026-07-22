import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.models.device_compliance_state import DeviceComplianceState
from src.models.enums import ComplianceStatus


async def get_by_device(
    session: AsyncSession, device_id: uuid.UUID
) -> DeviceComplianceState | None:
    return await session.get(DeviceComplianceState, device_id)


async def upsert(
    session: AsyncSession,
    *,
    device_id: uuid.UUID,
    policy_id: uuid.UUID | None,
    overall_status: ComplianceStatus,
    checked_at: datetime,
) -> DeviceComplianceState:
    """Current-state row, not history — see the model's docstring and
    ARCHITECTURE.md §11. Not called by anything in this slice yet (no
    compliance-check execution exists until the agent-side slice lands)."""
    state = await session.get(DeviceComplianceState, device_id)
    if state is None:
        state = DeviceComplianceState(
            device_id=device_id,
            policy_id=policy_id,
            overall_status=overall_status,
            last_checked_at=checked_at,
        )
        session.add(state)
    else:
        state.policy_id = policy_id
        state.overall_status = overall_status
        state.last_checked_at = checked_at
    await session.flush()
    return state
