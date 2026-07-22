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
os.environ.setdefault("CORS_ALLOWED_ORIGINS", '["http://localhost:3000"]')

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from src.main import app  # noqa: E402


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
