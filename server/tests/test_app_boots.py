"""Phase 1 smoke test: the app factory produces a working ASGI app, the
health endpoints respond, and the Jinja2 root page renders. Does not touch
the database — /health/ready is exercised separately once Postgres is
available (Docker Compose / CI). `client` fixture lives in conftest.py,
shared with the Phase 2 integration tests."""

from httpx import AsyncClient


async def test_health(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_health_live(client: AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200


async def test_index_renders(client: AsyncClient) -> None:
    response = await client.get("/")
    assert response.status_code == 200
    assert "AVPCM-ZT" in response.text


async def test_security_headers_present(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


async def test_cors_wildcard_never_configured() -> None:
    """Regression guard for v1's `allow_origins=["*"]` + `allow_credentials=True`
    misconfiguration — see ARCHITECTURE.md §10."""
    from src.config import get_settings

    assert "*" not in get_settings().cors_allowed_origins
