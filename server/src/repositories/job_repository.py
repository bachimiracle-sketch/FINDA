import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import JOB_TERMINAL_STATUSES, JobStatus, JobType
from src.models.job import Job

JOBS_IN_PROGRESS_STATUSES = (JobStatus.CLAIMED, JobStatus.RUNNING)


async def get_by_id(session: AsyncSession, job_id: uuid.UUID, tenant_id: uuid.UUID) -> Job | None:
    result = await session.execute(
        select(Job).where(Job.job_id == job_id, Job.tenant_id == tenant_id)
    )
    return result.scalar_one_or_none()


async def get_by_id_any_tenant(session: AsyncSession, job_id: uuid.UUID) -> Job | None:
    """Unscoped existence check — used only to distinguish "job doesn't
    exist" (404) from "job exists but isn't claimable/updatable right now"
    (409) after a conditional claim/update misses. Never returned directly
    to a caller outside its own tenant."""
    return await session.get(Job, job_id)


async def get_next_pending_for_device(session: AsyncSession, device_id: uuid.UUID) -> Job | None:
    result = await session.execute(
        select(Job)
        .where(Job.device_id == device_id, Job.status == JobStatus.PENDING)
        .order_by(Job.created_at)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def list_for_tenant(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    status: JobStatus | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Job]:
    stmt = select(Job).where(Job.tenant_id == tenant_id)
    if status is not None:
        stmt = stmt.where(Job.status == status)
    stmt = stmt.order_by(Job.created_at.desc()).offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def count_for_tenant(
    session: AsyncSession, tenant_id: uuid.UUID, *, status: JobStatus | None = None
) -> int:
    stmt = select(func.count()).select_from(Job).where(Job.tenant_id == tenant_id)
    if status is not None:
        stmt = stmt.where(Job.status == status)
    result = await session.execute(stmt)
    return result.scalar_one()


async def count_in_progress_by_type(
    session: AsyncSession, tenant_id: uuid.UUID
) -> dict[JobType, int]:
    stmt = (
        select(Job.type, func.count())
        .where(Job.tenant_id == tenant_id, Job.status.in_(JOBS_IN_PROGRESS_STATUSES))
        .group_by(Job.type)
    )
    result = await session.execute(stmt)
    return dict(result.tuples().all())


async def devices_with_pending_reboot(
    session: AsyncSession, tenant_id: uuid.UUID
) -> set[uuid.UUID]:
    stmt = (
        select(Job.device_id)
        .where(Job.tenant_id == tenant_id, Job.status == JobStatus.PENDING_REBOOT)
        .distinct()
    )
    result = await session.execute(stmt)
    return set(result.scalars().all())


async def create(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    job_type: JobType,
    payload: dict | None,
    parent_job_id: uuid.UUID | None = None,
) -> Job:
    job = Job(
        tenant_id=tenant_id,
        device_id=device_id,
        type=job_type,
        payload=payload,
        parent_job_id=parent_job_id,
    )
    session.add(job)
    await session.flush()
    return job


async def claim(session: AsyncSession, job_id: uuid.UUID, device_id: uuid.UUID) -> Job | None:
    """Atomic CAS: PENDING -> CLAIMED, scoped to the claiming device. Two
    concurrent claims on the same job race at the database level — exactly
    one UPDATE matches a row (Postgres evaluates the WHERE clause under the
    row lock it takes to perform the update), the other matches zero rows
    and gets None back. This is the fix for v1's runner, which never called
    a claim step at all — see ARCHITECTURE.md §5/§9."""
    stmt = (
        update(Job)
        .where(Job.job_id == job_id, Job.device_id == device_id, Job.status == JobStatus.PENDING)
        .values(status=JobStatus.CLAIMED)
        .returning(Job)
    )
    result = await session.execute(stmt)
    row = result.scalar_one_or_none()
    if row is not None:
        await session.flush()
    return row


async def update_status(
    session: AsyncSession,
    job_id: uuid.UUID,
    device_id: uuid.UUID,
    new_status: JobStatus,
    message: str | None,
) -> Job | None:
    """Atomic: only succeeds if the job is already past PENDING (i.e. was
    claimed first) — a job can never jump straight from PENDING to
    RUNNING/SUCCESS/FAILED/PENDING_REBOOT without an accepted claim."""
    completed_at = datetime.now(UTC) if new_status in JOB_TERMINAL_STATUSES else None
    stmt = (
        update(Job)
        .where(Job.job_id == job_id, Job.device_id == device_id, Job.status != JobStatus.PENDING)
        .values(status=new_status, last_message=message, completed_at=completed_at)
        .returning(Job)
    )
    result = await session.execute(stmt)
    row = result.scalar_one_or_none()
    if row is not None:
        await session.flush()
    return row


async def prune_older_than(session: AsyncSession, cutoff: datetime) -> int:
    """Deletes finished (SUCCESS/FAILED) jobs older than `cutoff` —
    "routine results," per ARCHITECTURE.md §11. PENDING_REBOOT is
    deliberately excluded via JOB_TERMINAL_STATUSES (it still needs
    another action). Findings and audit logs are untouched by this — they
    aren't Job rows."""
    stmt = delete(Job).where(Job.status.in_(JOB_TERMINAL_STATUSES), Job.created_at < cutoff)
    result = await session.execute(stmt)
    # session.execute()'s declared return type is the generic Result[Any];
    # at runtime a Core DELETE always yields a CursorResult, which does
    # have .rowcount.
    return result.rowcount  # type: ignore[attr-defined]
