"""The one documented demo-data fixture script (ARCHITECTURE.md §7: "Exactly
one seed/demo-data fixture script, not several overlapping ones" — v1 had
five different, overlapping DB setup scripts; this is deliberately the only
one here).

Idempotent-ish: re-running it adds a fresh batch under a new tenant name
suffix rather than erroring on unique-constraint collisions, so it's safe to
run repeatedly against a dev database.

Usage (from repo root):
    uv run python server/scripts/seed_demo_data.py
"""

import asyncio
import hashlib
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.session import async_session_factory  # noqa: E402
from src.models.device import Device  # noqa: E402
from src.models.enums import (  # noqa: E402
    DeviceStatus,
    FindingSeverity,
    FindingState,
    FindingType,
    JobStatus,
    JobType,
    PolicyRuleMode,
    PolicyScope,
    UserRole,
)
from src.models.finding import Finding  # noqa: E402
from src.models.job import Job  # noqa: E402
from src.repositories import tenant_repository  # noqa: E402
from src.services import auth_service, policy_service  # noqa: E402

DEMO_PASSWORD = "demo12345"  # nosec — throwaway local/dev demo data only


def _token_hash(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


async def main() -> None:
    async with async_session_factory() as session:
        tenant = await tenant_repository.create(session, name=f"Demo Tenant {uuid.uuid4().hex[:6]}")
        await session.commit()

        admin_email = f"demo-{tenant.tenant_id.hex[:8]}@finda.local"
        await auth_service.create_user(
            session,
            tenant_id=tenant.tenant_id,
            email=admin_email,
            password=DEMO_PASSWORD,
            role=UserRole.SUPER_ADMIN,
        )
        await session.commit()

        now = datetime.now(UTC)

        device_specs = [
            ("FIN-LT-0412", "Windows 11 23H2", 2, DeviceStatus.ONLINE),
            ("FIN-LT-0198", "Windows 11 22H2", 14, DeviceStatus.ONLINE),
            ("FIN-SV-0027", "Windows Server 2022", 1, DeviceStatus.ONLINE),
            ("FIN-LT-0355", "Windows 11 23H2", 6, DeviceStatus.ONLINE),
            ("FIN-SV-0033", "Windows Server 2019", 9, DeviceStatus.ONLINE),
            ("FIN-LT-0522", "Windows 11 23H2", 3, DeviceStatus.ONLINE),
            ("FIN-LT-0290", "Windows 10 22H2", 2 * 24 * 60, DeviceStatus.ONLINE),
            ("FIN-LT-0601", "Windows 11 23H2", 45, DeviceStatus.ONLINE),
            ("FIN-SV-0041", "Windows Server 2022", 5, DeviceStatus.ONLINE),
        ]
        devices: dict[str, Device] = {}
        for hostname, os_version, minutes_ago, status in device_specs:
            device = Device(
                tenant_id=tenant.tenant_id,
                hostname=hostname,
                os_version=os_version,
                agent_version="4.12.1",
                status=status,
                token_hash=_token_hash(f"{tenant.tenant_id}-{hostname}"),
                last_seen_at=now - timedelta(minutes=minutes_ago),
            )
            session.add(device)
            devices[hostname] = device
        await session.commit()

        await policy_service.create_policy(
            session,
            tenant_id=tenant.tenant_id,
            name="Require disk encryption",
            description="Every managed endpoint must have BitLocker (or equivalent) enabled and active.",
            scope=PolicyScope.DEVICE,
            group_id=None,
            rules=[
                {"check_type": "disk_encryption_enabled", "mode": PolicyRuleMode.ENFORCE, "parameters": None}
            ],
        )
        await policy_service.create_policy(
            session,
            tenant_id=tenant.tenant_id,
            name="Block RDP from WAN",
            description="RDP must not be reachable from outside the corporate network.",
            scope=PolicyScope.DEVICE,
            group_id=None,
            rules=[{"check_type": "rdp_disabled", "mode": PolicyRuleMode.ENFORCE, "parameters": None}],
        )
        await policy_service.create_policy(
            session,
            tenant_id=tenant.tenant_id,
            name="OS patch level",
            description="Installed patches must not be older than 14 days.",
            scope=PolicyScope.TENANT,
            group_id=None,
            rules=[
                {
                    "check_type": "patch_management",
                    "mode": PolicyRuleMode.ASSESS,
                    "parameters": {"max_age_days": 14},
                }
            ],
        )

        finding_specs = [
            ("FIN-LT-0412", FindingType.CVE, "CVE-2024-3094", "xz-utils backdoor", FindingSeverity.CRITICAL, 9.8, 3),
            ("FIN-SV-0027", FindingType.CVE, "CVE-2024-5108", "Unpatched RCE, Windows print spooler", FindingSeverity.CRITICAL, 9.1, 7),
            ("FIN-LT-0198", FindingType.CVE, None, "BitLocker disabled", FindingSeverity.HIGH, 7.4, None),
            ("FIN-SV-0027", FindingType.CVE, None, "RDP exposed to WAN", FindingSeverity.HIGH, 7.1, None),
            ("FIN-LT-0355", FindingType.CVE, None, "Blacklisted app found — uTorrent", FindingSeverity.MEDIUM, 5.2, None),
            ("FIN-SV-0033", FindingType.CVE, None, "TLS 1.0 still enabled", FindingSeverity.LOW, 3.4, None),
        ]
        for hostname, ftype, cve, title, severity, cvss, hours_left in finding_specs:
            finding = Finding(
                tenant_id=tenant.tenant_id,
                device_id=devices[hostname].device_id,
                finding_type=ftype,
                cve=cve,
                cvss=cvss,
                severity=severity,
                title=title,
                affected_component=None,
                evidence=None,
                recommended_fix=None,
                state=FindingState.OPEN,
                sla_due_at=(now + timedelta(hours=hours_left)) if hours_left else (now + timedelta(days=4)),
            )
            session.add(finding)
        await session.commit()

        job_specs = [
            ("FIN-LT-0412", JobType.PATCH, JobStatus.RUNNING, "Patch KB5034441", 5),
            ("FIN-SV-0033", JobType.VERIFY, JobStatus.SUCCESS, "Verify remediation", 40),
            ("FIN-LT-0198", JobType.SCAN, JobStatus.PENDING_REBOOT, "Full compliance scan", 90),
            ("FIN-SV-0041", JobType.PATCH, JobStatus.PENDING, None, 2),
            ("FIN-LT-0601", JobType.PATCH, JobStatus.RUNNING, None, 12),
        ]
        for hostname, job_type, status, message, minutes_ago in job_specs:
            job = Job(
                tenant_id=tenant.tenant_id,
                device_id=devices[hostname].device_id,
                type=job_type,
                status=status,
                last_message=message,
                created_at=now - timedelta(minutes=minutes_ago),
                completed_at=now - timedelta(minutes=max(minutes_ago - 2, 0)) if status == JobStatus.SUCCESS else None,
            )
            session.add(job)
        await session.commit()

        print("Seeded demo tenant:")
        print(f"  tenant_id = {tenant.tenant_id}")
        print(f"  login     = {admin_email}")
        print(f"  password  = {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
