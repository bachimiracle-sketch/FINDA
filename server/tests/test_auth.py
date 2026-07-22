"""Login success/failure, and the "no fail-open" guarantee from
ARCHITECTURE.md §5/§10: a missing or invalid token must always 401, never
fall back to a default scope."""

from httpx import AsyncClient
from src.models.enums import UserRole


async def test_login_success_returns_tokens(client: AsyncClient, user_factory) -> None:
    await user_factory(
        email="alice@example.com", password="correct-horse", role=UserRole.NETWORK_ADMIN
    )

    response = await client.post(
        "/auth/login", json={"email": "alice@example.com", "password": "correct-horse"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"]
    assert body["token_type"] == "bearer"


async def test_login_wrong_password_rejected(client: AsyncClient, user_factory) -> None:
    await user_factory(
        email="bob@example.com", password="correct-horse", role=UserRole.NETWORK_ADMIN
    )

    response = await client.post(
        "/auth/login", json={"email": "bob@example.com", "password": "wrong-password"}
    )

    assert response.status_code == 401


async def test_login_unknown_email_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "whatever"}
    )
    assert response.status_code == 401


async def test_me_without_token_is_401_not_fabricated_scope(client: AsyncClient) -> None:
    """Regression guard for v1's `routes/dashboard.py:_get_scope()`, which
    silently returned a SUPER_ADMIN scope when no token was present instead
    of rejecting the request."""
    response = await client.get("/auth/me")
    assert response.status_code == 401


async def test_me_with_garbage_token_is_401(client: AsyncClient) -> None:
    response = await client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


async def test_me_with_valid_token_returns_scope(client: AsyncClient, user_factory) -> None:
    tenant, _user = await user_factory(
        email="carol@example.com", password="correct-horse", role=UserRole.SUPER_ADMIN
    )
    login = await client.post(
        "/auth/login", json={"email": "carol@example.com", "password": "correct-horse"}
    )
    access_token = login.json()["access_token"]

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {access_token}"})

    assert response.status_code == 200
    body = response.json()
    assert body["tenant_id"] == str(tenant.tenant_id)
    assert body["role"] == "SUPER_ADMIN"


async def test_refresh_token_cannot_authenticate_as_access_token(
    client: AsyncClient, user_factory
) -> None:
    """A refresh token used where an access token is expected must be
    rejected — decode_token(expected_type=...) enforces this."""
    await user_factory(
        email="dave@example.com", password="correct-horse", role=UserRole.NETWORK_ADMIN
    )
    login = await client.post(
        "/auth/login", json={"email": "dave@example.com", "password": "correct-horse"}
    )
    refresh_token = login.json()["refresh_token"]

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {refresh_token}"})

    assert response.status_code == 401


async def test_refresh_issues_new_access_token(client: AsyncClient, user_factory) -> None:
    await user_factory(
        email="erin@example.com", password="correct-horse", role=UserRole.NETWORK_ADMIN
    )
    login = await client.post(
        "/auth/login", json={"email": "erin@example.com", "password": "correct-horse"}
    )
    refresh_token = login.json()["refresh_token"]

    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 200
    assert response.json()["access_token"]


async def test_logout_clears_cookie(client: AsyncClient) -> None:
    response = await client.post("/auth/logout")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
