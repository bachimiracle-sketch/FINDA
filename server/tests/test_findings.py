"""Finding creation via /scans/report, tenant-scoped reads, and the
SLA-clock calculation — same isolation pattern Phase 2 used for devices."""

from datetime import UTC, datetime

from httpx import AsyncClient
from src.models.enums import FindingSeverity, FindingType, UserRole
from src.repositories import device_repository, finding_repository, tenant_repository
from src.services import finding_service


async def _login(client: AsyncClient, email: str, password: str) -> str:
    response = await client.post("/auth/login", json={"email": email, "password": password})
    return response.json()["access_token"]


async def test_scan_report_creates_findings(client: AsyncClient, device_factory) -> None:
    _tenant, _device_id, device_token = await device_factory()

    response = await client.post(
        "/scans/report",
        headers={"Authorization": f"Bearer {device_token}"},
        json={
            "findings": [
                {
                    "finding_type": "CVE",
                    "title": "OpenSSL vulnerable to X",
                    "severity": "HIGH",
                    "cve": "CVE-2024-9999",
                    "cvss": 7.8,
                },
                {
                    "finding_type": "EOL",
                    "title": "Windows Server 2012 end of life",
                    "severity": "MEDIUM",
                    "eol_date": "2023-10-10T00:00:00Z",
                },
            ]
        },
    )

    assert response.status_code == 200
    assert len(response.json()["finding_ids"]) == 2


async def test_scan_report_requires_device_token(client: AsyncClient) -> None:
    response = await client.post("/scans/report", json={"findings": []})
    assert response.status_code == 401


async def test_list_and_get_findings(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="finding-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, _device_id, device_token = await device_factory(tenant=tenant)

    report = await client.post(
        "/scans/report",
        headers={"Authorization": f"Bearer {device_token}"},
        json={
            "findings": [
                {
                    "finding_type": "CVE",
                    "title": "Sample CVE",
                    "severity": "CRITICAL",
                    "cve": "CVE-2024-0001",
                    "cvss": 9.8,
                }
            ]
        },
    )
    finding_id = report.json()["finding_ids"][0]

    admin_token = await _login(client, "finding-admin@example.com", "pw")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    list_response = await client.get("/findings", headers=admin_headers)
    assert list_response.status_code == 200
    assert any(f["finding_id"] == finding_id for f in list_response.json())

    get_response = await client.get(f"/findings/{finding_id}", headers=admin_headers)
    assert get_response.status_code == 200
    body = get_response.json()
    assert body["cve"] == "CVE-2024-0001"
    assert body["severity"] == "CRITICAL"
    # CRITICAL -> 3-day SLA, see finding_service.SEVERITY_SLA_DAYS.
    assert body["sla_due_at"] is not None


async def test_findings_require_auth(client: AsyncClient) -> None:
    response = await client.get("/findings")
    assert response.status_code == 401


async def test_finding_lookup_blocked_across_tenants(db_session, tenant_cleanup) -> None:
    tenant_a = await tenant_repository.create(db_session, name="Finding tenant A")
    tenant_b = await tenant_repository.create(db_session, name="Finding tenant B")
    await db_session.commit()
    tenant_cleanup.append(tenant_a.tenant_id)
    tenant_cleanup.append(tenant_b.tenant_id)

    device_b = await device_repository.create(
        db_session,
        tenant_id=tenant_b.tenant_id,
        hostname="finding-isolation-device",
        os_version=None,
        token_hash="finding-isolation-token-hash",
    )
    await db_session.commit()

    created = await finding_service.create_findings(
        db_session,
        tenant_id=tenant_b.tenant_id,
        device_id=device_b.device_id,
        findings=[
            {
                "finding_type": FindingType.CVE,
                "title": "Tenant B only finding",
                "severity": FindingSeverity.LOW,
                "cve": "CVE-2024-1111",
                "cvss": 3.1,
            }
        ],
    )
    finding = created[0]

    blocked = await finding_repository.get_by_id(db_session, finding.finding_id, tenant_a.tenant_id)
    assert blocked is None

    allowed = await finding_repository.get_by_id(db_session, finding.finding_id, tenant_b.tenant_id)
    assert allowed is not None


async def test_sla_due_at_scales_with_severity(db_session, tenant_cleanup) -> None:
    tenant = await tenant_repository.create(db_session, name="SLA severity tenant")
    await db_session.commit()
    tenant_cleanup.append(tenant.tenant_id)

    device = await device_repository.create(
        db_session,
        tenant_id=tenant.tenant_id,
        hostname="sla-device",
        os_version=None,
        token_hash="sla-device-token-hash",
    )
    await db_session.commit()

    created = await finding_service.create_findings(
        db_session,
        tenant_id=tenant.tenant_id,
        device_id=device.device_id,
        findings=[
            {
                "finding_type": FindingType.CVE,
                "title": "Critical",
                "severity": FindingSeverity.CRITICAL,
            },
            {"finding_type": FindingType.CVE, "title": "Low", "severity": FindingSeverity.LOW},
        ],
    )
    critical, low = created

    now = datetime.now(UTC)
    assert critical.sla_due_at is not None
    assert low.sla_due_at is not None
    assert (critical.sla_due_at - now) < (low.sla_due_at - now)
