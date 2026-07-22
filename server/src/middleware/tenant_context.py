"""Decodes the caller's JWT (if any) exactly once per request and attaches
the result to `request.state.user_scope` — the one place this happens, per
ARCHITECTURE.md §3/§4. This middleware never blocks a request itself (health
checks, login, and agent-facing routes must stay reachable without a user
session); enforcement — raising 401 on a missing/invalid scope — is
`src.security.get_current_scope`, applied selectively via `Depends` on
routes that actually require a session.
"""

import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from src.models.enums import UserRole
from src.security import UserScope
from src.services import token_service


class TenantContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request.state.user_scope = _resolve_scope(request)
        return await call_next(request)


def _resolve_scope(request: Request) -> UserScope | None:
    token = _extract_token(request)
    if token is None:
        return None
    try:
        claims = token_service.decode_token(token, expected_type=token_service.ACCESS_TOKEN_TYPE)
        return UserScope(
            user_id=uuid.UUID(claims["sub"]),
            tenant_id=uuid.UUID(claims["tenant_id"]),
            role=UserRole(claims["role"]),
        )
    except (token_service.TokenError, KeyError, ValueError):
        # Any malformed/expired/tampered token is treated as "not
        # authenticated", never as a partially-trusted or default scope.
        return None


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.removeprefix("Bearer ")
    return request.cookies.get("access_token")
