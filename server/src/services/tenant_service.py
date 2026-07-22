import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.models.tenant import Tenant
from src.repositories import tenant_repository


async def get_tenant(session: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    return await tenant_repository.get_by_id(session, tenant_id)
