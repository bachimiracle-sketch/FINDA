from sqlalchemy.ext.asyncio import AsyncSession

from src.models.device import Device
from src.repositories import device_repository


async def record_heartbeat(session: AsyncSession, device: Device) -> None:
    await device_repository.update_heartbeat(session, device)
    await session.commit()
