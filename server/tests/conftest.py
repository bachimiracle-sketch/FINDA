"""Sets required-secret env vars before anything under src/ is imported.
Settings has no defaults for these (fail-fast on missing secrets is the
point — see ARCHITECTURE.md §8), so tests need placeholder values. Assigned
at module level, not inside a fixture, so this runs during collection —
before any test module in this directory imports `src.main`.

DATABASE_URL defaults to the isolated v2 dev Postgres from
infra/docker-compose.yml (port 5433 — see that file's comments for why not
5432). Integration tests below actually hit this database; CI overrides
this via real env vars set in .github/workflows/ci.yml, which take
precedence over setdefault here.
"""

import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://avpcm:avpcm@localhost:5433/avpcm")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-at-least-32-bytes-long")
os.environ.setdefault("PROVISIONING_SIGNING_KEY", "test-signing-key-at-least-32-bytes-long")
os.environ.setdefault("ADMIN_PASSWORD", "test-only-not-a-real-password")
os.environ.setdefault("CORS_ALLOWED_ORIGINS", '["http://localhost:3000"]')

import uuid  # noqa: E402
from datetime import timedelta  # noqa: E402

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402
from src.db.session import async_session_factory  # noqa: E402
from src.main import app  # noqa: E402
from src.models.enums import UserRole  # noqa: E402
from src.models.tenant import Tenant  # noqa: E402
from src.models.user import User  # noqa: E402
from src.repositories import tenant_repository  # noqa: E402
from src.services import auth_service, enrollment_service  # noqa: E402


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_session() -> AsyncSession:
    async with async_session_factory() as session:
        yield session


@pytest.fixture
async def tenant_cleanup(db_session: AsyncSession):
    """Tests append tenant_id after creating a tenant; cascade delete (see
    ondelete='CASCADE' on the FK columns) takes users/devices/jobs/policies/
    findings/etc. with it, so tests don't need per-table teardown."""
    created_tenant_ids: list = []
    yield created_tenant_ids
    for tenant_id in created_tenant_ids:
        tenant = await db_session.get(Tenant, tenant_id)
        if tenant is not None:
            await db_session.delete(tenant)
    await db_session.commit()


@pytest.fixture
def tenant_factory(db_session: AsyncSession, tenant_cleanup: list):
    """Bare tenant creation — the building block user_factory/device_factory
    use, exposed directly so tests can attach a user AND a device to the
    SAME tenant (needed for anything that requires an admin and a device to
    be co-tenant, e.g. creating/claiming a job)."""

    async def _make(name: str | None = None) -> Tenant:
        tenant = await tenant_repository.create(
            db_session, name=name or f"test-tenant-{uuid.uuid4()}"
        )
        await db_session.commit()
        tenant_cleanup.append(tenant.tenant_id)
        return tenant

    return _make


@pytest.fixture
def user_factory(db_session: AsyncSession, tenant_factory):
    """Returns (tenant, user); the plaintext password is whatever was
    passed in, for use against /auth/login. Pass an existing `tenant=` to
    attach the user to a tenant created elsewhere in the test instead of a
    fresh one."""

    async def _make(
        *,
        email: str,
        password: str,
        role: UserRole,
        tenant: Tenant | None = None,
        tenant_name: str | None = None,
    ) -> tuple[Tenant, User]:
        if tenant is None:
            tenant = await tenant_factory(tenant_name)

        user = await auth_service.create_user(
            db_session, tenant_id=tenant.tenant_id, email=email, password=password, role=role
        )
        await db_session.commit()
        return tenant, user

    return _make


@pytest.fixture
def device_factory(client: AsyncClient, db_session: AsyncSession, tenant_factory):
    """Enrolls a real device through the actual /agents/enroll HTTP
    endpoint (not a shortcut) — returns (tenant, device_id, device_token).
    Pass an existing `tenant=` to co-locate the device with a user/tenant
    created elsewhere in the test."""

    async def _make(
        *, tenant: Tenant | None = None, tenant_name: str | None = None, hostname: str | None = None
    ) -> tuple[Tenant, str, str]:
        if tenant is None:
            tenant = await tenant_factory(tenant_name)

        _key, code = await enrollment_service.create_enrollment_key(
            db_session, tenant.tenant_id, ttl=timedelta(hours=1)
        )
        response = await client.post(
            "/agents/enroll",
            json={
                "provisioning_code": code,
                "hostname": hostname or f"host-{uuid.uuid4()}",
                "os_version": "Windows 11",
            },
        )
        body = response.json()
        return tenant, body["device_id"], body["token"]

    return _make
