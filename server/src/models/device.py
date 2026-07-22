import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base
from src.models.enums import DeviceStatus


class Device(Base):
    __tablename__ = "devices"

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("device_groups.group_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    os_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[DeviceStatus] = mapped_column(
        Enum(DeviceStatus, name="device_status"), nullable=False, default=DeviceStatus.PENDING
    )
    # Opaque bearer token is hashed at rest — only the plaintext value returned
    # once, at enrollment. See ARCHITECTURE.md §2/§6 ("opaque bearer device
    # token") and src/security.py:hash_token.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Software inventory — a single current snapshot + change-detection hash,
    # not a normalized per-package history table. Proportional to what's
    # asked for in this slice; a full change-history table can follow later
    # if needed.
    software_inventory: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    software_inventory_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    software_inventory_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
