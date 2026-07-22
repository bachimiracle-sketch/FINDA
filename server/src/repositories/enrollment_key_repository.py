import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enrollment_key import EnrollmentKey
from src.models.enums import EnrollmentKeyStatus


async def get_by_hash(session: AsyncSession, key_hash: str) -> EnrollmentKey | None:
    result = await session.execute(
        select(EnrollmentKey).where(EnrollmentKey.key_hash == key_hash)
    )
    return result.scalar_one_or_none()


async def create(
    session: AsyncSession, *, tenant_id: uuid.UUID, key_hash: str, expires_at: datetime
) -> EnrollmentKey:
    key = EnrollmentKey(tenant_id=tenant_id, key_hash=key_hash, expires_at=expires_at)
    session.add(key)
    await session.flush()
    return key


async def mark_used(session: AsyncSession, key: EnrollmentKey, device_id: uuid.UUID) -> None:
    key.status = EnrollmentKeyStatus.USED
    key.used_at = datetime.now(UTC)
    key.used_by_device_id = device_id
    await session.flush()
