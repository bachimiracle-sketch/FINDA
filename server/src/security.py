"""Auth dependencies shared by every protected route — this is the "single
dependency, not re-implemented per route" mechanism ARCHITECTURE.md §5/§10
calls for, fixing v1's `routes/dashboard.py:_get_scope()` fail-open bug
(missing/invalid token silently became a fabricated SUPER_ADMIN scope
there). Here, a missing or invalid token always raises 401 — there is no
other code path.

TenantContextMiddleware (src/middleware/tenant_context.py) does the actual
JWT decoding once per request and attaches the result (or None) to
`request.state.user_scope`. `get_current_scope` below only ever reads that
already-computed value and enforces it.
"""

import hashlib
import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.device import Device
from src.models.enums import UserRole
from src.repositories import device_repository


def hash_token(value: str) -> str:
    """Opaque high-entropy secrets (device tokens, enrollment keys) are
    hashed at rest with a fast hash, not Argon2 — they're not human-chosen
    passwords, they're already high-entropy random values, so a slow KDF
    buys nothing and only adds latency to every agent request."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class UserScope:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: UserRole

    def is_super_admin(self) -> bool:
        return self.role == UserRole.SUPER_ADMIN

    def is_network_admin(self) -> bool:
        return self.role == UserRole.NETWORK_ADMIN


def get_current_scope(request: Request) -> UserScope:
    scope = getattr(request.state, "user_scope", None)
    if scope is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    return scope


def require_super_admin(scope: UserScope = Depends(get_current_scope)) -> UserScope:
    if not scope.is_super_admin():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="SUPER_ADMIN role required"
        )
    return scope


async def get_current_device(
    request: Request, db: AsyncSession = Depends(get_db_session)
) -> Device:
    """Device-token equivalent of get_current_scope — the opaque bearer
    token itself is the device's identity, looked up by its hash. Used by
    every agent-facing route past /agents/enroll."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    token = auth_header.removeprefix("Bearer ")
    device = await device_repository.get_by_token_hash(db, hash_token(token))
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid device token"
        )
    return device
