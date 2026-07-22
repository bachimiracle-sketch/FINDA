import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.models.device import Device
from src.models.enums import DeviceStatus
from src.repositories import device_repository


async def record_heartbeat(session: AsyncSession, device: Device) -> None:
    await device_repository.update_heartbeat(session, device)
    await session.commit()


async def list_devices(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    search: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Device]:
    return await device_repository.list_for_tenant(
        session, tenant_id, search=search, limit=limit, offset=offset
    )


async def count_devices(
    session: AsyncSession, tenant_id: uuid.UUID, *, search: str | None = None
) -> int:
    return await device_repository.count_for_tenant(session, tenant_id, search=search)


def compute_effective_status(device: Device, *, now: datetime | None = None) -> DeviceStatus:
    """Two-tier offline detection using the cadence values already in
    config.py — see ARCHITECTURE.md §6. Pure function; doesn't touch the
    DB. Computed lazily on read (see refresh_status) rather than via a
    background scheduler, since no scheduling infrastructure exists yet
    (Redis/RQ is a later slice)."""
    settings = get_settings()
    now = now or datetime.now(UTC)

    if device.status == DeviceStatus.PENDING or device.last_seen_at is None:
        return device.status

    elapsed = now - device.last_seen_at
    heartbeat_interval = timedelta(seconds=settings.agent_heartbeat_interval_seconds)
    offline_suspected_after = (
        heartbeat_interval * settings.agent_offline_suspected_after_missed_heartbeats
    )
    degraded_after = heartbeat_interval * settings.agent_offline_after_missed_heartbeats

    if elapsed >= offline_suspected_after:
        return DeviceStatus.OFFLINE_SUSPECTED
    if elapsed >= degraded_after:
        return DeviceStatus.DEGRADED
    return DeviceStatus.ONLINE


async def refresh_status(session: AsyncSession, device: Device) -> Device:
    effective = compute_effective_status(device)
    if effective != device.status:
        device.status = effective
        await session.flush()
        await session.commit()
    return device


def _fingerprint_software(software: list[dict]) -> str:
    """sha256 of the sorted, normalized (name, version) list — same idea as
    v1's generate_software_fingerprint(), used to detect whether anything
    actually changed since the last report."""
    normalized = sorted(
        (str(item.get("name", "")).strip().lower(), str(item.get("version", "")).strip().lower())
        for item in software
    )
    payload = json.dumps(normalized, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def report_inventory(session: AsyncSession, device: Device, software: list[dict]) -> Device:
    """Single current snapshot + change-detection hash — see the Device
    model's comment for why this isn't a normalized history table. Also
    counts as proof of life, same as a heartbeat."""
    new_hash = _fingerprint_software(software)
    if new_hash != device.software_inventory_hash:
        device.software_inventory = software
        device.software_inventory_hash = new_hash
        device.software_inventory_updated_at = datetime.now(UTC)
    await device_repository.update_heartbeat(session, device)
    await session.commit()
    return device
