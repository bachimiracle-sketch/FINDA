"""App factory: lifespan, middleware wiring, router registration. No route
handlers live here — see ARCHITECTURE.md §3 ("main.py ... no routes here").
"""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler as default_http_exception_handler
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.middleware.cors import CORSMiddleware

from src.config import get_settings
from src.db.session import async_session_factory
from src.middleware.request_logging import RequestLoggingMiddleware
from src.middleware.security_headers import SecurityHeadersMiddleware
from src.middleware.tenant_context import TenantContextMiddleware
from src.routes import (
    agents,
    auth,
    compliance,
    dashboard,
    findings,
    health,
    jobs,
    policies,
    scans,
    tenants,
)
from src.services.auth_service import ensure_default_admin
from src.templating import templates

logging.basicConfig(level=logging.INFO)

STATIC_DIR = Path(__file__).parent / "static"

limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    async with async_session_factory() as session:
        await ensure_default_admin(session)
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(title="AVPCM-ZT", lifespan=lifespan)

    app.state.limiter = limiter
    # slowapi's handler signature is narrower than Starlette's generic Exception
    # handler type — a known, harmless mismatch between the two libraries' stubs.
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    async def _http_exception_handler(request: Request, exc: HTTPException) -> Response:
        # get_current_scope (src/security.py) raises a plain 401 for any
        # missing/invalid session — correct for the JSON API, but a raw
        # 401 body is bad UX for a browser navigating to a dashboard page.
        # Redirect those specifically; every other status/route keeps
        # FastAPI's normal JSON error response untouched.
        if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse(url="/auth/login", status_code=303)
        return await default_http_exception_handler(request, exc)

    # Same narrower-signature/Starlette-stub mismatch as the slowapi handler above.
    app.add_exception_handler(HTTPException, _http_exception_handler)  # type: ignore[arg-type]

    # Middleware executes bottom-to-top; CORS added last so it wraps everything.
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(TenantContextMiddleware)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(agents.router)
    app.include_router(policies.router)
    app.include_router(jobs.router)
    app.include_router(scans.router)
    app.include_router(findings.router)
    app.include_router(dashboard.router)
    app.include_router(tenants.router)
    app.include_router(compliance.router)

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "index.html")

    return app


app = create_app()
