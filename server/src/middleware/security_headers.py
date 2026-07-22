from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Baseline security headers on every response. v1 had a reasonable
    version of this (`middleware.py`) — kept, not redesigned."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # style-src allows 'unsafe-inline' — the dashboard uses inline
        # style="" for data-driven values (e.g. severity-bar segment
        # widths) that can't be expressed as a static utility class.
        # script-src stays strict (self only, no unsafe-inline/eval) —
        # that's the directive that actually matters for CSP's threat
        # model (script injection), and every script in this app is a
        # self-hosted file (htmx.min.js, theme.js, login.js), never inline.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:"
        )
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response
