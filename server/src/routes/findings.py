"""Tenant-scoped finding reads. Not in the original router sketch in
ARCHITECTURE.md §3 — added here for the same reason routes/auth.py was
added in Phase 2: a small, clearly-scoped JSON API that the dashboard slice
will later call through the same finding_service functions, rather than
inventing a second read path once HTMX partials exist. See ARCHITECTURE.md
§3 note.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.enums import FindingSeverity, FindingState, FindingType
from src.models.finding import Finding
from src.security import UserScope, get_current_scope
from src.services import finding_service

router = APIRouter(prefix="/findings", tags=["findings"])


class FindingResponse(BaseModel):
    finding_id: str
    device_id: str
    finding_type: FindingType
    cve: str | None
    cvss: float | None
    severity: FindingSeverity
    title: str
    affected_component: str | None
    evidence: str | None
    recommended_fix: str | None
    state: FindingState
    sla_due_at: str | None


def _to_response(finding: Finding) -> FindingResponse:
    return FindingResponse(
        finding_id=str(finding.finding_id),
        device_id=str(finding.device_id),
        finding_type=finding.finding_type,
        cve=finding.cve,
        cvss=finding.cvss,
        severity=finding.severity,
        title=finding.title,
        affected_component=finding.affected_component,
        evidence=finding.evidence,
        recommended_fix=finding.recommended_fix,
        state=finding.state,
        sla_due_at=finding.sla_due_at.isoformat() if finding.sla_due_at else None,
    )


@router.get("", response_model=list[FindingResponse])
async def list_findings(
    device_id: uuid.UUID | None = None,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> list[FindingResponse]:
    findings = await finding_service.list_findings(db, scope.tenant_id, device_id)
    return [_to_response(f) for f in findings]


@router.get("/{finding_id}", response_model=FindingResponse)
async def get_finding(
    finding_id: uuid.UUID,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> FindingResponse:
    finding = await finding_service.get_finding(db, finding_id, scope.tenant_id)
    if finding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Finding not found")
    return _to_response(finding)
