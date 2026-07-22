import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base
from src.models.enums import ComplianceStatus


class DeviceComplianceState(Base):
    """One row per device — current state, not history. Kept indefinitely
    per ARCHITECTURE.md §11 (it's what the dashboard/policy engine read, not
    an audit trail — findings and audit_logs are the audit trail).

    Nothing in this slice writes to this table yet — actual compliance
    check execution is agent-side and out of scope here (see task
    instructions: "don't touch agent checks/executors"). The model and
    repository exist so that slice has a table to write into.
    """

    __tablename__ = "device_compliance_state"

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.device_id", ondelete="CASCADE"), primary_key=True
    )
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("policies.policy_id", ondelete="SET NULL"), nullable=True
    )
    overall_status: Mapped[ComplianceStatus] = mapped_column(
        Enum(ComplianceStatus, name="compliance_status"), nullable=False
    )
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
