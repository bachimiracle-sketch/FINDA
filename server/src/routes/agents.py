"""Agent-facing handshake: enroll (provisioning-code + HMAC signature
authenticated), validate-tenant (public sanity check), heartbeat/inventory/
job polling (opaque device-bearer-token authenticated — the pattern every
authenticated agent route reuses). See ARCHITECTURE.md §5/§9.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.device import Device
from src.models.enums import JobStatus
from src.security import get_current_device
from src.services import device_service, enrollment_service, job_service, tenant_service

router = APIRouter(prefix="/agents", tags=["agents"])


class EnrollRequest(BaseModel):
    provisioning_code: str
    hostname: str
    os_version: str | None = None


class EnrollResponse(BaseModel):
    device_id: str
    tenant_id: str
    token: str


@router.post("/enroll", response_model=EnrollResponse)
async def enroll(
    body: EnrollRequest, db: AsyncSession = Depends(get_db_session)
) -> EnrollResponse:
    try:
        device, token = await enrollment_service.enroll_device(
            db, body.provisioning_code, body.hostname, body.os_version
        )
    except enrollment_service.EnrollmentError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return EnrollResponse(
        device_id=str(device.device_id), tenant_id=str(device.tenant_id), token=token
    )


@router.get("/validate-tenant")
async def validate_tenant(
    tenant_id: uuid.UUID, db: AsyncSession = Depends(get_db_session)
) -> dict[str, bool]:
    tenant = await tenant_service.get_tenant(db, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown tenant")
    return {"ok": True}


@router.post("/heartbeat")
async def heartbeat(
    device: Device = Depends(get_current_device), db: AsyncSession = Depends(get_db_session)
) -> dict[str, bool]:
    await device_service.record_heartbeat(db, device)
    return {"ok": True}


class SoftwareItem(BaseModel):
    name: str
    version: str


class InventoryReportRequest(BaseModel):
    software: list[SoftwareItem] = []


@router.post("/inventory")
async def report_inventory(
    body: InventoryReportRequest,
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    await device_service.report_inventory(db, device, [s.model_dump() for s in body.software])
    return {"ok": True}


class PendingJobPayload(BaseModel):
    job_id: str
    type: str
    payload: dict | None


class PendingJobResponse(BaseModel):
    job: PendingJobPayload | None


@router.get("/jobs/pending", response_model=PendingJobResponse)
async def get_pending_job(
    device: Device = Depends(get_current_device), db: AsyncSession = Depends(get_db_session)
) -> PendingJobResponse:
    job = await job_service.get_next_pending_job(db, device.device_id)
    if job is None:
        return PendingJobResponse(job=None)
    return PendingJobResponse(
        job=PendingJobPayload(job_id=str(job.job_id), type=job.type.value, payload=job.payload)
    )


class ClaimJobRequest(BaseModel):
    job_id: uuid.UUID


@router.post("/jobs/claim")
async def claim_job(
    body: ClaimJobRequest,
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    try:
        await job_service.claim_job(db, body.job_id, device.device_id)
    except job_service.JobNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except job_service.JobNotClaimableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return {"ok": True}


class UpdateJobRequest(BaseModel):
    job_id: uuid.UUID
    status: JobStatus
    message: str | None = None


@router.post("/jobs/update")
async def update_job(
    body: UpdateJobRequest,
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    try:
        await job_service.update_job_status(
            db, body.job_id, device.device_id, body.status, body.message
        )
    except job_service.JobNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except job_service.JobNotUpdatableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return {"ok": True}
