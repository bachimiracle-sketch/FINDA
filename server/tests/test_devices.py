"""Software inventory reporting and the two-tier offline/degraded
detection — item 2 of this slice."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from src.config import get_settings
from src.models.device import Device
from src.models.enums import DeviceStatus
from src.services import device_service


async def test_inventory_report_updates_device_and_counts_as_heartbeat(
    client: AsyncClient, device_factory, db_session
) -> None:
    _tenant, device_id, device_token = await device_factory()

    response = await client.post(
        "/agents/inventory",
        headers={"Authorization": f"Bearer {device_token}"},
        json={
            "software": [
                {"name": "7-Zip", "version": "23.01"},
                {"name": "Git", "version": "2.44"},
            ]
        },
    )
    assert response.status_code == 200

    device = await db_session.get(Device, uuid.UUID(device_id))
    assert device is not None
    assert device.software_inventory_hash is not None
    assert device.last_seen_at is not None
    assert device.status == DeviceStatus.ONLINE


async def test_inventory_report_hash_unchanged_when_software_unchanged(
    client: AsyncClient, device_factory, db_session
) -> None:
    _tenant, device_id, device_token = await device_factory()
    headers = {"Authorization": f"Bearer {device_token}"}
    payload = {"software": [{"name": "7-Zip", "version": "23.01"}]}

    await client.post("/agents/inventory", headers=headers, json=payload)
    device = await db_session.get(Device, uuid.UUID(device_id))
    first_updated_at = device.software_inventory_updated_at
    first_hash = device.software_inventory_hash

    await client.post("/agents/inventory", headers=headers, json=payload)
    await db_session.refresh(device)

    assert device.software_inventory_hash == first_hash
    assert device.software_inventory_updated_at == first_updated_at


def test_compute_effective_status_online_when_recent() -> None:
    device = Device(
        hostname="x", token_hash="y", status=DeviceStatus.ONLINE, last_seen_at=datetime.now(UTC)
    )
    assert device_service.compute_effective_status(device) == DeviceStatus.ONLINE


def test_compute_effective_status_degraded_after_threshold() -> None:
    settings = get_settings()
    elapsed = timedelta(
        seconds=settings.agent_heartbeat_interval_seconds
        * settings.agent_offline_after_missed_heartbeats
    )
    device = Device(
        hostname="x",
        token_hash="y",
        status=DeviceStatus.ONLINE,
        last_seen_at=datetime.now(UTC) - elapsed,
    )
    assert device_service.compute_effective_status(device) == DeviceStatus.DEGRADED


def test_compute_effective_status_offline_suspected_after_threshold() -> None:
    settings = get_settings()
    elapsed = timedelta(
        seconds=settings.agent_heartbeat_interval_seconds
        * settings.agent_offline_suspected_after_missed_heartbeats
    )
    device = Device(
        hostname="x",
        token_hash="y",
        status=DeviceStatus.ONLINE,
        last_seen_at=datetime.now(UTC) - elapsed,
    )
    assert device_service.compute_effective_status(device) == DeviceStatus.OFFLINE_SUSPECTED


def test_compute_effective_status_pending_device_stays_pending() -> None:
    """A device that has never sent a heartbeat stays PENDING regardless
    of elapsed time — it isn't "offline," it just hasn't checked in yet."""
    device = Device(hostname="x", token_hash="y", status=DeviceStatus.PENDING, last_seen_at=None)
    assert device_service.compute_effective_status(device) == DeviceStatus.PENDING
