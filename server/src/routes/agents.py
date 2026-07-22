"""Agent-facing handshake: enroll (provisioning-code + HMAC signature
authenticated), validate-tenant (public sanity check), heartbeat (opaque
device-bearer-token authenticated — the pattern every authenticated agent
route reuses). See ARCHITECTURE.md §5/§9.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.device import Device
from src.security import get_current_device
from src.services import device_service, enrollment_service, tenant_service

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
