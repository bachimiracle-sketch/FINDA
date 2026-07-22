"""Agent enrollment handshake: HMAC-signed provisioning codes, single-use
enrollment keys, opaque bearer device tokens for everything after
(ARCHITECTURE.md §2/§5/§6)."""

from datetime import timedelta

from httpx import AsyncClient
from src.repositories import tenant_repository
from src.services import enrollment_service


async def _make_tenant(db_session, tenant_cleanup, name: str):
    tenant = await tenant_repository.create(db_session, name=name)
    await db_session.commit()
    tenant_cleanup.append(tenant.tenant_id)
    return tenant


async def test_enroll_with_valid_code_succeeds(
    client: AsyncClient, db_session, tenant_cleanup
) -> None:
    tenant = await _make_tenant(db_session, tenant_cleanup, "Enroll OK tenant")
    _key, code = await enrollment_service.create_enrollment_key(
        db_session, tenant.tenant_id, ttl=timedelta(hours=1)
    )

    response = await client.post(
        "/agents/enroll",
        json={"provisioning_code": code, "hostname": "test-host-01", "os_version": "Windows 11"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["tenant_id"] == str(tenant.tenant_id)
    assert body["device_id"]
    assert body["token"]


async def test_enroll_with_reused_code_rejected(
    client: AsyncClient, db_session, tenant_cleanup
) -> None:
    tenant = await _make_tenant(db_session, tenant_cleanup, "Reuse tenant")
    _key, code = await enrollment_service.create_enrollment_key(
        db_session, tenant.tenant_id, ttl=timedelta(hours=1)
    )

    first = await client.post(
        "/agents/enroll",
        json={"provisioning_code": code, "hostname": "first-device", "os_version": None},
    )
    assert first.status_code == 200

    second = await client.post(
        "/agents/enroll",
        json={"provisioning_code": code, "hostname": "second-device", "os_version": None},
    )

    assert second.status_code == 400
    assert "already used" in second.json()["detail"]


async def test_enroll_with_expired_code_rejected(
    client: AsyncClient, db_session, tenant_cleanup
) -> None:
    tenant = await _make_tenant(db_session, tenant_cleanup, "Expired tenant")
    _key, code = await enrollment_service.create_enrollment_key(
        db_session, tenant.tenant_id, ttl=timedelta(seconds=-1)
    )

    response = await client.post(
        "/agents/enroll",
        json={"provisioning_code": code, "hostname": "late-device", "os_version": None},
    )

    assert response.status_code == 400
    assert "expired" in response.json()["detail"]


async def test_enroll_with_tampered_signature_rejected(client: AsyncClient) -> None:
    import base64
    import json
    import uuid

    forged = base64.urlsafe_b64encode(
        json.dumps(
            {"v": 1, "tid": str(uuid.uuid4()), "key": "forged-key", "sig": "not-a-real-signature"}
        ).encode()
    ).decode()

    response = await client.post(
        "/agents/enroll",
        json={"provisioning_code": forged, "hostname": "attacker-device", "os_version": None},
    )

    assert response.status_code == 400
    assert "signature" in response.json()["detail"]


async def test_enroll_with_malformed_code_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/agents/enroll",
        json={"provisioning_code": "not-base64-at-all!!!", "hostname": "x", "os_version": None},
    )
    assert response.status_code == 400


async def test_heartbeat_requires_device_token(client: AsyncClient) -> None:
    response = await client.post("/agents/heartbeat")
    assert response.status_code == 401


async def test_heartbeat_with_valid_device_token_succeeds(
    client: AsyncClient, db_session, tenant_cleanup
) -> None:
    tenant = await _make_tenant(db_session, tenant_cleanup, "Heartbeat tenant")
    _key, code = await enrollment_service.create_enrollment_key(
        db_session, tenant.tenant_id, ttl=timedelta(hours=1)
    )
    enroll_response = await client.post(
        "/agents/enroll",
        json={"provisioning_code": code, "hostname": "heartbeat-device", "os_version": None},
    )
    device_token = enroll_response.json()["token"]

    response = await client.post(
        "/agents/heartbeat", headers={"Authorization": f"Bearer {device_token}"}
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


async def test_heartbeat_with_bogus_token_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/agents/heartbeat", headers={"Authorization": "Bearer not-a-real-device-token"}
    )
    assert response.status_code == 401


async def test_validate_tenant_known_tenant_ok(
    client: AsyncClient, db_session, tenant_cleanup
) -> None:
    tenant = await _make_tenant(db_session, tenant_cleanup, "Validate tenant test")

    response = await client.get(f"/agents/validate-tenant?tenant_id={tenant.tenant_id}")

    assert response.status_code == 200


async def test_validate_tenant_unknown_tenant_404(client: AsyncClient) -> None:
    import uuid

    response = await client.get(f"/agents/validate-tenant?tenant_id={uuid.uuid4()}")
    assert response.status_code == 404
