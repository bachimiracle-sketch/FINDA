import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.device import Device
from src.models.enums import DeviceStatus


async def get_by_id(
    session: AsyncSession, device_id: uuid.UUID, tenant_id: uuid.UUID
) -> Device | None:
    """Tenant-scoped by construction — a device_id that exists under a
    different tenant returns None rather than the row. This is the tenant
    isolation mechanism from ARCHITECTURE.md §4: the filter lives here,
    once, not re-implemented per route."""
    result = await session.execute(
        select(Device).where(Device.device_id == device_id, Device.tenant_id == tenant_id)
    )
    return result.scalar_one_or_none()


async def get_by_token_hash(session: AsyncSession, token_hash: str) -> Device | None:
    """Pre-auth lookup — the caller doesn't know its tenant yet, the token
    itself resolves identity. Used only by the device bearer-auth dependency."""
    result = await session.execute(select(Device).where(Device.token_hash == token_hash))
    return result.scalar_one_or_none()


async def list_for_tenant(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    search: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Device]:
    stmt = select(Device).where(Device.tenant_id == tenant_id)
    if search:
        stmt = stmt.where(Device.hostname.ilike(f"%{search}%"))
    stmt = stmt.order_by(Device.hostname).offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def count_for_tenant(
    session: AsyncSession, tenant_id: uuid.UUID, *, search: str | None = None
) -> int:
    stmt = select(func.count()).select_from(Device).where(Device.tenant_id == tenant_id)
    if search:
        stmt = stmt.where(Device.hostname.ilike(f"%{search}%"))
    result = await session.execute(stmt)
    return result.scalar_one()


async def create(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    hostname: str,
    os_version: str | None,
    token_hash: str,
) -> Device:
    device = Device(
        tenant_id=tenant_id, hostname=hostname, os_version=os_version, token_hash=token_hash
    )
    session.add(device)
    await session.flush()
    return device


async def update_heartbeat(session: AsyncSession, device: Device) -> None:
    device.last_seen_at = datetime.now(UTC)
    device.status = DeviceStatus.ONLINE
    await session.flush()
