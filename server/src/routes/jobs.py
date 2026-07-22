"""Admin-facing job creation/read, plus manual retention trigger.
Agent-facing poll/claim/update lives under /agents/* (routes/agents.py) —
see ARCHITECTURE.md §5.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.enums import JobStatus, JobType
from src.models.job import Job
from src.security import UserScope, get_current_scope, require_super_admin
from src.services import job_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


class CreateJobRequest(BaseModel):
    device_id: uuid.UUID
    type: JobType
    payload: dict | None = None


class JobResponse(BaseModel):
    job_id: str
    device_id: str
    type: JobType
    status: JobStatus
    payload: dict | None
    last_message: str | None


def _to_response(job: Job) -> JobResponse:
    return JobResponse(
        job_id=str(job.job_id),
        device_id=str(job.device_id),
        type=job.type,
        status=job.status,
        payload=job.payload,
        last_message=job.last_message,
    )


@router.post("", response_model=JobResponse)
async def create_job(
    body: CreateJobRequest,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> JobResponse:
    try:
        job = await job_service.create_job(
            db,
            tenant_id=scope.tenant_id,
            device_id=body.device_id,
            job_type=body.type,
            payload=body.payload,
        )
    except job_service.JobError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_response(job)


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> JobResponse:
    job = await job_service.get_job(db, job_id, scope.tenant_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return _to_response(job)


@router.post("/prune-routine")
async def prune_routine_jobs(
    scope: UserScope = Depends(require_super_admin), db: AsyncSession = Depends(get_db_session)
) -> dict[str, int]:
    """Manual trigger for the retention policy in ARCHITECTURE.md §11 — a
    scheduled/cron version is Phase 3-tail/Redis-RQ work; this makes the
    behavior itself real and testable now."""
    deleted = await job_service.prune_routine_jobs(db)
    return {"deleted": deleted}
