"""Password hashing and user authentication. Argon2id params
(time_cost=2, memory_cost=65536) match v1's — those were correct there and
are kept as-is (ARCHITECTURE.md §2). There is exactly one hashing path;
v1 had a second, unsalted-SHA-256 path reachable via password reset
(`group_service.py:reset_user_password`) that does not exist here.
"""

import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.models.enums import UserRole
from src.models.user import User
from src.repositories import tenant_repository, user_repository

_hasher = PasswordHasher(time_cost=2, memory_cost=65536)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError):
        return False


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await user_repository.get_by_id(session, user_id)


async def authenticate_user(session: AsyncSession, email: str, password: str) -> User | None:
    user = await user_repository.get_by_email(session, email)
    if user is None or not user.is_active:
        # Same response either way — don't let timing/response shape reveal
        # whether an email exists.
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


async def create_user(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    email: str,
    password: str,
    role: UserRole,
) -> User:
    return await user_repository.create(
        session,
        tenant_id=tenant_id,
        email=email,
        password_hash=hash_password(password),
        role=role,
    )


async def ensure_default_admin(session: AsyncSession) -> None:
    """First-run bootstrap: seed one SUPER_ADMIN from required env vars if
    it doesn't already exist. Unlike v1's `Admin@1234!` fallback, there is
    no default password — `ADMIN_PASSWORD` is a required setting with no
    default (src/config.py), so a misconfigured deployment fails at
    startup instead of shipping a known credential (ARCHITECTURE.md §8/§10).
    """
    settings = get_settings()
    existing = await user_repository.get_by_email(session, settings.admin_username)
    if existing is not None:
        return

    tenant = await tenant_repository.get_by_name(session, "Default")
    if tenant is None:
        tenant = await tenant_repository.create(session, name="Default")

    await create_user(
        session,
        tenant_id=tenant.tenant_id,
        email=settings.admin_username,
        password=settings.admin_password,
        role=UserRole.SUPER_ADMIN,
    )
    await session.commit()
