"""Policy CRUD through the single service implementation, and tenant-scoped
policy queries — same isolation pattern Phase 2 used for devices (see
test_tenant_isolation.py)."""

from httpx import AsyncClient
from src.models.enums import PolicyScope, UserRole
from src.repositories import policy_repository, tenant_repository
from src.services import policy_service


async def _login(client: AsyncClient, email: str, password: str) -> str:
    response = await client.post("/auth/login", json={"email": email, "password": password})
    return response.json()["access_token"]


async def test_create_policy_with_rules(client: AsyncClient, user_factory) -> None:
    _tenant, _user = await user_factory(
        email="policy-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    token = await _login(client, "policy-admin@example.com", "pw")

    response = await client.post(
        "/policies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Baseline hardening",
            "description": "Firewall + disk encryption",
            "rules": [
                {"check_type": "firewall_enabled", "mode": "ENFORCE"},
                {"check_type": "disk_encryption_enabled", "mode": "ASSESS", "parameters": {"x": 1}},
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Baseline hardening"
    assert len(body["rules"]) == 2
    check_types = {r["check_type"] for r in body["rules"]}
    assert check_types == {"firewall_enabled", "disk_encryption_enabled"}


async def test_create_policy_rejects_unknown_check_type(client: AsyncClient, user_factory) -> None:
    _tenant, _user = await user_factory(
        email="bad-check@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    token = await _login(client, "bad-check@example.com", "pw")

    response = await client.post(
        "/policies",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Bogus", "rules": [{"check_type": "not_a_real_check", "mode": "ASSESS"}]},
    )

    assert response.status_code == 400


async def test_list_and_get_policy(client: AsyncClient, user_factory) -> None:
    _tenant, _user = await user_factory(
        email="list-policy@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    token = await _login(client, "list-policy@example.com", "pw")
    headers = {"Authorization": f"Bearer {token}"}

    create = await client.post("/policies", headers=headers, json={"name": "P1", "rules": []})
    policy_id = create.json()["policy_id"]

    list_response = await client.get("/policies", headers=headers)
    assert list_response.status_code == 200
    assert any(p["policy_id"] == policy_id for p in list_response.json())

    get_response = await client.get(f"/policies/{policy_id}", headers=headers)
    assert get_response.status_code == 200
    assert get_response.json()["policy_id"] == policy_id


async def test_assign_policy_rejects_device_from_another_tenant(
    client: AsyncClient, user_factory, device_factory
) -> None:
    _admin_tenant, _user = await user_factory(
        email="assign-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    # device_factory creates its own, separate tenant — the admin above has
    # no relationship to it.
    _device_tenant, device_id, _token = await device_factory()

    login_token = await _login(client, "assign-admin@example.com", "pw")
    headers = {"Authorization": f"Bearer {login_token}"}

    create = await client.post(
        "/policies", headers=headers, json={"name": "Assign test", "rules": []}
    )
    policy_id = create.json()["policy_id"]

    response = await client.post(
        f"/policies/{policy_id}/assign", headers=headers, json={"device_id": device_id}
    )
    assert response.status_code == 400


async def test_assign_policy_same_tenant_succeeds(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="same-tenant-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, _token = await device_factory(tenant=tenant)

    token = await _login(client, "same-tenant-admin@example.com", "pw")
    headers = {"Authorization": f"Bearer {token}"}

    create = await client.post(
        "/policies", headers=headers, json={"name": "Same tenant assign", "rules": []}
    )
    policy_id = create.json()["policy_id"]

    response = await client.post(
        f"/policies/{policy_id}/assign", headers=headers, json={"device_id": device_id}
    )
    assert response.status_code == 200
    assert response.json()["assignment_id"]


async def test_policy_lookup_blocked_across_tenants(db_session, tenant_cleanup) -> None:
    tenant_a = await tenant_repository.create(db_session, name="Policy tenant A")
    tenant_b = await tenant_repository.create(db_session, name="Policy tenant B")
    await db_session.commit()
    tenant_cleanup.append(tenant_a.tenant_id)
    tenant_cleanup.append(tenant_b.tenant_id)

    policy = await policy_service.create_policy(
        db_session,
        tenant_id=tenant_b.tenant_id,
        name="Tenant B only",
        description=None,
        scope=PolicyScope.DEVICE,
        group_id=None,
        rules=[],
    )

    blocked = await policy_repository.get_by_id(db_session, policy.policy_id, tenant_a.tenant_id)
    assert blocked is None

    allowed = await policy_repository.get_by_id(db_session, policy.policy_id, tenant_b.tenant_id)
    assert allowed is not None
