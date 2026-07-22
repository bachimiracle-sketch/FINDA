import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.models.device_group import DeviceGroup


async def get_by_id(
    session: AsyncSession, group_id: uuid.UUID, tenant_id: uuid.UUID
) -> DeviceGroup | None:
    group = await session.get(DeviceGroup, group_id)
    if group is None or group.tenant_id != tenant_id:
        return None
    return group


async def create(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    name: str,
    parent_group_id: uuid.UUID | None = None,
) -> DeviceGroup:
    group = DeviceGroup(tenant_id=tenant_id, name=name, parent_group_id=parent_group_id)
    session.add(group)
    await session.flush()
    return group
