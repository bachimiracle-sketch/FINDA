"""Tenant lookups. `/me` demonstrates the tenant-scoping dependency for any
authenticated role; `/{tenant_id}` demonstrates RBAC (SUPER_ADMIN only) —
see ARCHITECTURE.md §5/§9. Create/update/usage land in Phase 3 alongside the
dashboard that would drive them.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.security import UserScope, get_current_scope, require_super_admin
from src.services import tenant_service

router = APIRouter(prefix="/tenants", tags=["tenants"])


class TenantResponse(BaseModel):
    tenant_id: str
    name: str


@router.get("/me", response_model=TenantResponse)
async def get_my_tenant(
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> TenantResponse:
    tenant = await tenant_service.get_tenant(db, scope.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return TenantResponse(tenant_id=str(tenant.tenant_id), name=tenant.name)


@router.get("/{tenant_id}", response_model=TenantResponse)
async def get_tenant(
    tenant_id: uuid.UUID,
    scope: UserScope = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> TenantResponse:
    tenant = await tenant_service.get_tenant(db, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return TenantResponse(tenant_id=str(tenant.tenant_id), name=tenant.name)
