"""Finding creation/read. CVE matching (NVD sync) and EOL tracking sources
are later slices — this only covers the data model and create/read, per
the task scope. Severity maps to an SLA-clock deadline at creation time;
the reporting UI that reads it is a later slice too.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import FindingSeverity, FindingState
from src.models.finding import Finding
from src.repositories import device_repository, finding_repository

SEVERITY_SLA_DAYS: dict[FindingSeverity, int] = {
    FindingSeverity.CRITICAL: 3,
    FindingSeverity.HIGH: 7,
    FindingSeverity.MEDIUM: 30,
    FindingSeverity.LOW: 90,
}


class FindingError(Exception):
    """Any reason a finding operation must be rejected."""


def _sla_due_at(severity: FindingSeverity, created_at: datetime) -> datetime:
    return created_at + timedelta(days=SEVERITY_SLA_DAYS[severity])


async def create_findings(
    session: AsyncSession, *, tenant_id: uuid.UUID, device_id: uuid.UUID, findings: list[dict]
) -> list[Finding]:
    device = await device_repository.get_by_id(session, device_id, tenant_id)
    if device is None:
        raise FindingError("device not found")

    now = datetime.now(UTC)
    created: list[Finding] = []
    for item in findings:
        severity = item["severity"]
        finding = Finding(
            tenant_id=tenant_id,
            device_id=device_id,
            finding_type=item["finding_type"],
            cve=item.get("cve"),
            cvss=item.get("cvss"),
            eol_date=item.get("eol_date"),
            severity=severity,
            title=item["title"],
            affected_component=item.get("affected_component"),
            evidence=item.get("evidence"),
            recommended_fix=item.get("recommended_fix"),
            sla_due_at=_sla_due_at(severity, now),
        )
        created.append(await finding_repository.create(session, finding))
    await session.commit()
    return created


async def get_finding(
    session: AsyncSession, finding_id: uuid.UUID, tenant_id: uuid.UUID
) -> Finding | None:
    return await finding_repository.get_by_id(session, finding_id, tenant_id)


async def list_findings(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID | None = None,
    *,
    state: FindingState | None = None,
    severity: FindingSeverity | None = None,
    search: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Finding]:
    return await finding_repository.list_for_tenant(
        session,
        tenant_id,
        device_id=device_id,
        state=state,
        severity=severity,
        search=search,
        limit=limit,
        offset=offset,
    )


async def count_findings(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID | None = None,
    *,
    state: FindingState | None = None,
    severity: FindingSeverity | None = None,
    search: str | None = None,
) -> int:
    return await finding_repository.count_for_tenant(
        session, tenant_id, device_id=device_id, state=state, severity=severity, search=search
    )


async def count_open_by_severity(
    session: AsyncSession, tenant_id: uuid.UUID
) -> dict[FindingSeverity, int]:
    return await finding_repository.count_open_by_severity(session, tenant_id)


async def count_open_by_device(session: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, int]:
    return await finding_repository.count_open_by_device(session, tenant_id)
