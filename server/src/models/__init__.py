# Importing every model module registers its class on Base.metadata, which
# is what Alembic autogenerate (server/alembic/env.py) and create_all() key
# off of.
#
# Phase 2 slice: tenant, user, device, enrollment_key.
# Phase 3 slice 1 (core compliance loop): device_group, policy, policy_rule,
# policy_assignment, device_compliance_state, job, finding.
from src.models.device import Device
from src.models.device_compliance_state import DeviceComplianceState
from src.models.device_group import DeviceGroup
from src.models.enrollment_key import EnrollmentKey
from src.models.finding import Finding
from src.models.job import Job
from src.models.policy import Policy
from src.models.policy_assignment import PolicyAssignment
from src.models.policy_rule import PolicyRule
from src.models.tenant import Tenant
from src.models.user import User

__all__ = [
    "Device",
    "DeviceComplianceState",
    "DeviceGroup",
    "EnrollmentKey",
    "Finding",
    "Job",
    "Policy",
    "PolicyAssignment",
    "PolicyRule",
    "Tenant",
    "User",
]
