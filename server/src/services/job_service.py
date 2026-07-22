"""Job lifecycle: create -> claim -> status updates -> terminal. The claim
step is enforced here, not optional — v1's actual agent runner skipped
straight from "pending" to execution despite the protocol documenting a
claim endpoint. See ARCHITECTURE.md §5/§9 and job_repository.claim/
update_status for the atomic compare-and-swap that makes this race-safe.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.models.enums import JobStatus, JobType
from src.models.job import Job
from src.repositories import device_repository, job_repository


class JobError(Exception):
    """Any reason a job operation must be rejected."""


class JobNotFoundError(JobError):
    pass


class JobNotClaimableError(JobError):
    pass


class JobNotUpdatableError(JobError):
    pass


async def create_job(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    job_type: JobType,
    payload: dict | None,
) -> Job:
    device = await device_repository.get_by_id(session, device_id, tenant_id)
    if device is None:
        raise JobError("device not found")
    job = await job_repository.create(
        session, tenant_id=tenant_id, device_id=device_id, job_type=job_type, payload=payload
    )
    await session.commit()
    return job


async def get_job(session: AsyncSession, job_id: uuid.UUID, tenant_id: uuid.UUID) -> Job | None:
    return await job_repository.get_by_id(session, job_id, tenant_id)


async def get_next_pending_job(session: AsyncSession, device_id: uuid.UUID) -> Job | None:
    return await job_repository.get_next_pending_for_device(session, device_id)


async def list_jobs(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    status: JobStatus | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Job]:
    return await job_repository.list_for_tenant(
        session, tenant_id, status=status, limit=limit, offset=offset
    )


async def count_jobs(
    session: AsyncSession, tenant_id: uuid.UUID, *, status: JobStatus | None = None
) -> int:
    return await job_repository.count_for_tenant(session, tenant_id, status=status)


async def count_in_progress_by_type(
    session: AsyncSession, tenant_id: uuid.UUID
) -> dict[JobType, int]:
    return await job_repository.count_in_progress_by_type(session, tenant_id)


async def devices_with_pending_reboot(
    session: AsyncSession, tenant_id: uuid.UUID
) -> set[uuid.UUID]:
    return await job_repository.devices_with_pending_reboot(session, tenant_id)


async def claim_job(session: AsyncSession, job_id: uuid.UUID, device_id: uuid.UUID) -> Job:
    claimed = await job_repository.claim(session, job_id, device_id)
    if claimed is not None:
        await session.commit()
        return claimed

    # The atomic UPDATE matched zero rows — figure out why, for the error
    # message only. Never leaks whether a job exists under a different
    # device/tenant beyond "not found".
    existing = await job_repository.get_by_id_any_tenant(session, job_id)
    if existing is None or existing.device_id != device_id:
        raise JobNotFoundError("job not found")
    raise JobNotClaimableError(f"job is not claimable (current status: {existing.status.value})")


async def update_job_status(
    session: AsyncSession,
    job_id: uuid.UUID,
    device_id: uuid.UUID,
    new_status: JobStatus,
    message: str | None = None,
) -> Job:
    if new_status in (JobStatus.PENDING, JobStatus.CLAIMED):
        raise JobNotUpdatableError(
            f"{new_status.value} is not a valid update target — PENDING is the initial "
            "state and CLAIMED is set only by the claim step"
        )
    updated = await job_repository.update_status(session, job_id, device_id, new_status, message)
    if updated is not None:
        await session.commit()
        return updated

    existing = await job_repository.get_by_id_any_tenant(session, job_id)
    if existing is None or existing.device_id != device_id:
        raise JobNotFoundError("job not found")
    if existing.status == JobStatus.PENDING:
        raise JobNotUpdatableError("job must be claimed before its status can be updated")
    raise JobNotUpdatableError(f"job cannot transition from {existing.status.value}")


async def prune_routine_jobs(session: AsyncSession) -> int:
    """Deletes finished jobs older than settings.routine_result_retention_days
    — the "routine results" retention policy from ARCHITECTURE.md §11.
    Findings and audit logs are a different table entirely and are never
    touched by this."""
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(days=settings.routine_result_retention_days)
    deleted = await job_repository.prune_older_than(session, cutoff)
    await session.commit()
    return deleted
