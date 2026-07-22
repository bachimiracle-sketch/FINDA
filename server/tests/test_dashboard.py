"""Dashboard pages: auth redirect behavior (browser vs API), tenant
isolation across all four pages, and the HTMX filter partials — same
isolation pattern Phase 2/3 used for the JSON API (test_tenant_isolation.py,
test_policies.py, test_findings.py)."""

import uuid

from httpx import AsyncClient
from src.db.session import async_session_factory
from src.models.enums import FindingSeverity, FindingType, JobType, PolicyScope, UserRole
from src.repositories import device_repository, job_repository, tenant_repository
from src.services import auth_service, finding_service, policy_service


async def _login(client: AsyncClient, email: str, password: str) -> str:
    response = await client.post("/auth/login", json={"email": email, "password": password})
    return response.json()["access_token"]


async def test_login_page_renders(client: AsyncClient) -> None:
    response = await client.get("/auth/login")
    assert response.status_code == 200
    assert "login-form" in response.text


async def test_dashboard_without_token_is_401_for_json_accept(client: AsyncClient) -> None:
    response = await client.get("/dashboard")
    assert response.status_code == 401


async def test_dashboard_without_token_redirects_for_html_accept(client: AsyncClient) -> None:
    response = await client.get(
        "/dashboard", headers={"Accept": "text/html"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/auth/login"


async def test_overview_shows_real_kpis(client: AsyncClient, user_factory, device_factory) -> None:
    tenant, _user = await user_factory(
        email="overview-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant)
    await client.post(
        "/scans/report",
        headers={"Authorization": f"Bearer {device_token}"},
        json={
            "findings": [
                {
                    "finding_type": "CVE",
                    "title": "Sample",
                    "severity": "CRITICAL",
                    "cve": "CVE-2099-0001",
                    "cvss": 9.9,
                }
            ]
        },
    )
    token = await _login(client, "overview-admin@example.com", "pw")

    response = await client.get("/dashboard", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert "Fleet overview" in response.text
    assert "/ 1</span>" in response.text  # devices online / total, both real, both 1
    assert "CVE-2099-0001" in response.text


async def test_devices_page_is_tenant_scoped(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="devpage-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, _device_id, _token = await device_factory(tenant=tenant, hostname="MY-TENANT-DEVICE")
    # A device under a completely different tenant must never show up here.
    await device_factory(hostname="OTHER-TENANT-DEVICE")

    admin_token = await _login(client, "devpage-admin@example.com", "pw")
    response = await client.get(
        "/dashboard/devices", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert response.status_code == 200
    assert "MY-TENANT-DEVICE" in response.text
    assert "OTHER-TENANT-DEVICE" not in response.text


async def test_devices_table_htmx_status_filter(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="devfilter-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant, hostname="CLEAN-DEVICE")
    await client.post("/agents/heartbeat", headers={"Authorization": f"Bearer {device_token}"})

    admin_token = await _login(client, "devfilter-admin@example.com", "pw")
    headers = {"Authorization": f"Bearer {admin_token}"}

    compliant_only = await client.get("/dashboard/devices/table?status=compliant", headers=headers)
    assert compliant_only.status_code == 200
    assert "CLEAN-DEVICE" in compliant_only.text

    noncompliant_only = await client.get(
        "/dashboard/devices/table?status=noncompliant", headers=headers
    )
    assert "CLEAN-DEVICE" not in noncompliant_only.text


async def test_findings_page_is_tenant_scoped(
    client: AsyncClient, device_factory, user_factory
) -> None:
    tenant, _user = await user_factory(
        email="findpage-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant)
    await client.post(
        "/scans/report",
        headers={"Authorization": f"Bearer {device_token}"},
        json={
            "findings": [
                {"finding_type": "CVE", "title": "Mine only", "severity": "HIGH", "cvss": 7.0}
            ]
        },
    )

    # A finding under a different tenant/device must never show up here.
    _other_tenant, _other_device_id, other_token = await device_factory()
    await client.post(
        "/scans/report",
        headers={"Authorization": f"Bearer {other_token}"},
        json={
            "findings": [
                {"finding_type": "CVE", "title": "Not mine", "severity": "HIGH", "cvss": 7.0}
            ]
        },
    )

    admin_token = await _login(client, "findpage-admin@example.com", "pw")
    response = await client.get(
        "/dashboard/findings", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert response.status_code == 200
    assert "Mine only" in response.text
    assert "Not mine" not in response.text


async def test_findings_table_severity_filter(
    client: AsyncClient, db_session, tenant_cleanup
) -> None:
    tenant = await tenant_repository.create(db_session, name="findings-filter-tenant")
    await db_session.commit()
    tenant_cleanup.append(tenant.tenant_id)

    device = await device_repository.create(
        db_session,
        tenant_id=tenant.tenant_id,
        hostname="filter-device",
        os_version=None,
        token_hash="filter-device-token-hash",
    )
    await db_session.commit()

    await finding_service.create_findings(
        db_session,
        tenant_id=tenant.tenant_id,
        device_id=device.device_id,
        findings=[
            {
                "finding_type": FindingType.CVE,
                "title": "Crit one",
                "severity": FindingSeverity.CRITICAL,
            },
            {"finding_type": FindingType.CVE, "title": "Low one", "severity": FindingSeverity.LOW},
        ],
    )

    await auth_service.create_user(
        db_session,
        tenant_id=tenant.tenant_id,
        email="sevfilter-admin@example.com",
        password="pw",
        role=UserRole.NETWORK_ADMIN,
    )
    await db_session.commit()
    token = await _login(client, "sevfilter-admin@example.com", "pw")
    headers = {"Authorization": f"Bearer {token}"}

    critical_only = await client.get(
        "/dashboard/findings/table?severity=CRITICAL", headers=headers
    )
    assert "Crit one" in critical_only.text
    assert "Low one" not in critical_only.text


async def test_jobs_page_is_tenant_scoped(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="jobspage-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, _token = await device_factory(tenant=tenant)
    other_tenant, other_device_id, _other_token = await device_factory()

    async with async_session_factory() as session:
        await job_repository.create(
            session,
            tenant_id=tenant.tenant_id,
            device_id=uuid.UUID(device_id),
            job_type=JobType.SCAN,
            payload=None,
        )
        await job_repository.create(
            session,
            tenant_id=other_tenant.tenant_id,
            device_id=uuid.UUID(other_device_id),
            job_type=JobType.PATCH,
            payload=None,
        )
        await session.commit()

    admin_token = await _login(client, "jobspage-admin@example.com", "pw")
    response = await client.get(
        "/dashboard/jobs", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert response.status_code == 200
    assert "Showing 1 of 1" in response.text


async def test_policies_page_lists_only_own_tenant(client: AsyncClient, user_factory) -> None:
    tenant, _user = await user_factory(
        email="policiespage-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    other_tenant, _other_user = await user_factory(
        email="other-policies-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )

    async with async_session_factory() as session:
        await policy_service.create_policy(
            session,
            tenant_id=tenant.tenant_id,
            name="My Policy",
            description=None,
            scope=PolicyScope.DEVICE,
            group_id=None,
            rules=[],
        )
        await policy_service.create_policy(
            session,
            tenant_id=other_tenant.tenant_id,
            name="Not My Policy",
            description=None,
            scope=PolicyScope.DEVICE,
            group_id=None,
            rules=[],
        )

    token = await _login(client, "policiespage-admin@example.com", "pw")
    response = await client.get(
        "/dashboard/policies", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert "My Policy" in response.text
    assert "Not My Policy" not in response.text
