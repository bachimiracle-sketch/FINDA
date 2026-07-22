"""Login/refresh/logout/me. A dedicated router rather than endpoints inline
on `app` or folded into dashboard.py — v1 had ~30 endpoints registered
directly on `app`, auth among them; every endpoint here goes through a
router instead (ARCHITECTURE.md §5/§10).
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.session import get_db_session
from src.security import UserScope, get_current_scope
from src.services import auth_service, token_service
from src.templating import templates

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/login", response_class=HTMLResponse, include_in_schema=False)
async def login_page(request: Request) -> HTMLResponse:
    """GET /auth/login — the only server-rendered page outside /dashboard/*.
    A minimal form driving the JSON POST /auth/login below via fetch()
    (static/js/login.js; CSP has no 'unsafe-inline' for scripts, so no
    inline script). Not part of the
    mockups; added so the dashboard slice is actually reachable from a
    browser instead of only via curl + a manually-carried cookie."""
    return templates.TemplateResponse(request, "auth/login.html")


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class ScopeResponse(BaseModel):
    user_id: str
    tenant_id: str
    role: str


def _set_access_cookie(response: Response, access_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        "access_token",
        access_token,
        httponly=True,
        samesite="lax",
        secure=settings.environment != "development",
        max_age=settings.jwt_access_token_ttl_minutes * 60,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    user = await auth_service.authenticate_user(db, body.email, body.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    access_token = token_service.create_access_token(user.user_id, user.tenant_id, user.role)
    refresh_token = token_service.create_refresh_token(user.user_id)
    _set_access_cookie(response, access_token)
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    try:
        claims = token_service.decode_token(
            body.refresh_token, expected_type=token_service.REFRESH_TOKEN_TYPE
        )
        user_id = uuid.UUID(claims["sub"])
    except (token_service.TokenError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
        ) from exc

    user = await auth_service.get_user_by_id(db, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
        )

    access_token = token_service.create_access_token(user.user_id, user.tenant_id, user.role)
    new_refresh_token = token_service.create_refresh_token(user.user_id)
    _set_access_cookie(response, access_token)
    return TokenResponse(access_token=access_token, refresh_token=new_refresh_token)


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    # Stateless JWT — see src/services/token_service.py module docstring for
    # why this doesn't (yet) revoke the token server-side.
    response.delete_cookie("access_token")
    return {"ok": True}


@router.get("/me", response_model=ScopeResponse)
async def me(scope: UserScope = Depends(get_current_scope)) -> ScopeResponse:
    return ScopeResponse(
        user_id=str(scope.user_id), tenant_id=str(scope.tenant_id), role=scope.role.value
    )
