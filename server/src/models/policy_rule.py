import uuid

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base
from src.models.enums import PolicyRuleMode


class PolicyRule(Base):
    __tablename__ = "policy_rules"

    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("policies.policy_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Not a DB-level enum — the fixed set of check_types is a product-spec
    # constant (see policy_service.KNOWN_CHECK_TYPES), validated at the
    # service layer rather than coupling the schema to the agent-side check
    # registry, which is a separate slice.
    check_type: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[PolicyRuleMode] = mapped_column(
        Enum(PolicyRuleMode, name="policy_rule_mode"), nullable=False
    )
    parameters: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
