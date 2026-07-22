import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import FindingSeverity, FindingState
from src.models.finding import Finding


async def get_by_id(
    session: AsyncSession, finding_id: uuid.UUID, tenant_id: uuid.UUID
) -> Finding | None:
    result = await session.execute(
        select(Finding).where(Finding.finding_id == finding_id, Finding.tenant_id == tenant_id)
    )
    return result.scalar_one_or_none()


def _apply_filters(
    stmt,
    tenant_id: uuid.UUID,
    *,
    device_id: uuid.UUID | None,
    state: FindingState | None,
    severity: FindingSeverity | None,
    search: str | None,
):
    stmt = stmt.where(Finding.tenant_id == tenant_id)
    if device_id is not None:
        stmt = stmt.where(Finding.device_id == device_id)
    if state is not None:
        stmt = stmt.where(Finding.state == state)
    if severity is not None:
        stmt = stmt.where(Finding.severity == severity)
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(or_(Finding.title.ilike(pattern), Finding.cve.ilike(pattern)))
    return stmt


async def list_for_tenant(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    device_id: uuid.UUID | None = None,
    state: FindingState | None = None,
    severity: FindingSeverity | None = None,
    search: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Finding]:
    stmt = _apply_filters(
        select(Finding),
        tenant_id,
        device_id=device_id,
        state=state,
        severity=severity,
        search=search,
    )
    # Mockups sort the findings list by SLA remaining — soonest-due first,
    # findings with no SLA (shouldn't normally happen) sort last.
    stmt = stmt.order_by(Finding.sla_due_at.asc().nulls_last(), Finding.created_at.desc())
    stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def count_for_tenant(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    device_id: uuid.UUID | None = None,
    state: FindingState | None = None,
    severity: FindingSeverity | None = None,
    search: str | None = None,
) -> int:
    stmt = _apply_filters(
        select(func.count()).select_from(Finding),
        tenant_id,
        device_id=device_id,
        state=state,
        severity=severity,
        search=search,
    )
    result = await session.execute(stmt)
    return result.scalar_one()


async def count_open_by_severity(
    session: AsyncSession, tenant_id: uuid.UUID
) -> dict[FindingSeverity, int]:
    stmt = (
        select(Finding.severity, func.count())
        .where(Finding.tenant_id == tenant_id, Finding.state == FindingState.OPEN)
        .group_by(Finding.severity)
    )
    result = await session.execute(stmt)
    return dict(result.tuples().all())


async def count_open_by_device(session: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, int]:
    stmt = (
        select(Finding.device_id, func.count())
        .where(Finding.tenant_id == tenant_id, Finding.state == FindingState.OPEN)
        .group_by(Finding.device_id)
    )
    result = await session.execute(stmt)
    return dict(result.tuples().all())


async def create(session: AsyncSession, finding: Finding) -> Finding:
    session.add(finding)
    await session.flush()
    return finding
