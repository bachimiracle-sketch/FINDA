"""Tenant isolation actually blocking cross-tenant access, and RBAC enforced
through the shared dependency — ARCHITECTURE.md §4/§5/§10 (v1's per-route
`f"AND {alias}.group_id = '{scope.group_id}'"` string interpolation; here
the filter lives once, in device_repository.get_by_id)."""

from httpx import AsyncClient
from src.models.enums import UserRole
from src.repositories import device_repository, tenant_repository


async def test_device_lookup_blocked_across_tenants(db_session, tenant_cleanup) -> None:
    tenant_a = await tenant_repository.create(db_session, name="Tenant A - isolation test")
    tenant_b = await tenant_repository.create(db_session, name="Tenant B - isolation test")
    await db_session.commit()
    tenant_cleanup.append(tenant_a.tenant_id)
    tenant_cleanup.append(tenant_b.tenant_id)

    device_b = await device_repository.create(
        db_session,
        tenant_id=tenant_b.tenant_id,
        hostname="device-under-b",
        os_version=None,
        token_hash="unused-hash-for-isolation-test",
    )
    await db_session.commit()

    # Tenant A must never be able to read tenant B's device by ID.
    blocked = await device_repository.get_by_id(db_session, device_b.device_id, tenant_a.tenant_id)
    assert blocked is None

    # The device's own tenant can, of course, read it.
    allowed = await device_repository.get_by_id(db_session, device_b.device_id, tenant_b.tenant_id)
    assert allowed is not None
    assert allowed.device_id == device_b.device_id


async def test_list_for_tenant_never_leaks_other_tenants(db_session, tenant_cleanup) -> None:
    tenant_a = await tenant_repository.create(db_session, name="Tenant A - list test")
    tenant_b = await tenant_repository.create(db_session, name="Tenant B - list test")
    await db_session.commit()
    tenant_cleanup.append(tenant_a.tenant_id)
    tenant_cleanup.append(tenant_b.tenant_id)

    await device_repository.create(
        db_session, tenant_id=tenant_a.tenant_id, hostname="a-1", os_version=None, token_hash="a1"
    )
    await device_repository.create(
        db_session, tenant_id=tenant_b.tenant_id, hostname="b-1", os_version=None, token_hash="b1"
    )
    await db_session.commit()

    devices_for_a = await device_repository.list_for_tenant(db_session, tenant_a.tenant_id)

    assert {d.hostname for d in devices_for_a} == {"a-1"}


async def test_network_admin_cannot_read_another_tenant(client: AsyncClient, user_factory) -> None:
    tenant, _user = await user_factory(
        email="target-tenant-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _other_tenant, _other_user = await user_factory(
        email="network-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    login = await client.post(
        "/auth/login", json={"email": "network-admin@example.com", "password": "pw"}
    )
    access_token = login.json()["access_token"]

    response = await client.get(
        f"/tenants/{tenant.tenant_id}", headers={"Authorization": f"Bearer {access_token}"}
    )

    assert response.status_code == 403


async def test_super_admin_can_read_any_tenant(client: AsyncClient, user_factory) -> None:
    tenant, _user = await user_factory(
        email="target-tenant-2@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _sa_tenant, _sa_user = await user_factory(
        email="super-admin@example.com", password="pw", role=UserRole.SUPER_ADMIN
    )
    login = await client.post(
        "/auth/login", json={"email": "super-admin@example.com", "password": "pw"}
    )
    access_token = login.json()["access_token"]

    response = await client.get(
        f"/tenants/{tenant.tenant_id}", headers={"Authorization": f"Bearer {access_token}"}
    )

    assert response.status_code == 200
    assert response.json()["tenant_id"] == str(tenant.tenant_id)


async def test_tenants_me_returns_callers_own_tenant(client: AsyncClient, user_factory) -> None:
    tenant, _user = await user_factory(
        email="own-tenant@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    login = await client.post(
        "/auth/login", json={"email": "own-tenant@example.com", "password": "pw"}
    )
    access_token = login.json()["access_token"]

    response = await client.get("/tenants/me", headers={"Authorization": f"Bearer {access_token}"})

    assert response.status_code == 200
    assert response.json()["tenant_id"] == str(tenant.tenant_id)


async def test_tenants_me_requires_auth(client: AsyncClient) -> None:
    response = await client.get("/tenants/me")
    assert response.status_code == 401
