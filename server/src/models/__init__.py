# Importing every model module registers its class on Base.metadata, which
# is what Alembic autogenerate (server/alembic/env.py) and create_all() key
# off of.
#
# Phase 2 slice: tenant, user, device, enrollment_key.
from src.models.device import Device
from src.models.enrollment_key import EnrollmentKey
from src.models.tenant import Tenant
from src.models.user import User

__all__ = [
    "Device",
    "EnrollmentKey",
    "Tenant",
    "User",
]
