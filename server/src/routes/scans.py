"""Agent-facing scan result reporting — creates findings. NVD/EOL sync
that would generate these automatically is a later slice; for now the
agent (or a test) supplies the finding data directly."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.device import Device
from src.models.enums import FindingSeverity, FindingType
from src.security import get_current_device
from src.services import finding_service

router = APIRouter(prefix="/scans", tags=["scans"])


class FindingReport(BaseModel):
    finding_type: FindingType
    title: str
    severity: FindingSeverity
    cve: str | None = None
    cvss: float | None = None
    eol_date: datetime | None = None
    affected_component: str | None = None
    evidence: str | None = None
    recommended_fix: str | None = None


class ScanReportRequest(BaseModel):
    findings: list[FindingReport] = []


@router.post("/report")
async def report_scan(
    body: ScanReportRequest,
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, list[str]]:
    try:
        created = await finding_service.create_findings(
            db,
            tenant_id=device.tenant_id,
            device_id=device.device_id,
            findings=[f.model_dump() for f in body.findings],
        )
    except finding_service.FindingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"finding_ids": [str(f.finding_id) for f in created]}
