"""JWT access/refresh tokens. Stateless by design — logout (routes/auth.py)
is client-side-only for now; a server-side revocation list is a Redis-backed
feature deferred to the Phase 3 tail alongside the rest of the caching layer
(ARCHITECTURE.md §9), which is an acceptable trade-off given short-lived
access tokens (default 15 min, see src/config.py).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from src.config import get_settings
from src.models.enums import UserRole

ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


class TokenError(Exception):
    """Base for any token that must not be trusted."""


class TokenExpiredError(TokenError):
    pass


class TokenInvalidError(TokenError):
    pass


def _encode(claims: dict[str, Any], ttl: timedelta) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {**claims, "iat": now, "exp": now + ttl}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=ALGORITHM)


def create_access_token(user_id: uuid.UUID, tenant_id: uuid.UUID, role: UserRole) -> str:
    settings = get_settings()
    return _encode(
        {
            "sub": str(user_id),
            "tenant_id": str(tenant_id),
            "role": role.value,
            "type": ACCESS_TOKEN_TYPE,
        },
        timedelta(minutes=settings.jwt_access_token_ttl_minutes),
    )


def create_refresh_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    return _encode(
        {"sub": str(user_id), "type": REFRESH_TOKEN_TYPE},
        timedelta(days=settings.jwt_refresh_token_ttl_days),
    )


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    """Raises TokenExpiredError/TokenInvalidError — never returns a partial
    or default claim set. Callers must treat any exception here as
    "not authenticated", not fall back to a default scope (see
    ARCHITECTURE.md §5/§10 — v1's fail-open `_get_scope()` bug)."""
    settings = get_settings()
    try:
        claims: dict[str, Any] = jwt.decode(
            token, settings.jwt_secret_key, algorithms=[ALGORITHM]
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError from exc
    except jwt.InvalidTokenError as exc:
        raise TokenInvalidError from exc

    if claims.get("type") != expected_type:
        raise TokenInvalidError(f"expected a {expected_type} token")
    return claims
