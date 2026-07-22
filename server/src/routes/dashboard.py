"""Admin dashboard: Jinja2 + HTMX pages for devices, policies, findings,
jobs. Every handler here calls the same service functions the JSON-facing
routers use — no second implementation of any operation (v1's duplicated
policy-CRUD anti-pattern; see ARCHITECTURE.md §5/§10). Session-authenticated
via the same get_current_scope dependency as the JSON API; missing/invalid
token is always 401, never a fail-open SUPER_ADMIN fallback (v1's
`_get_scope()` bug).

Device "compliance state" badges shown here (Compliant/Non-compliant/
Pending reboot/Offline) are derived in this route layer from three real,
already-built signals — connectivity (device_service.compute_effective_status),
open findings per device, and PENDING_REBOOT jobs — not from a fabricated
field. This composition is presentation logic specific to how the dashboard
visualizes existing data, not a reusable domain rule, so it lives here
rather than in any one service. Real compliance-check execution (the agent
side) is a separate, later slice; device_compliance_state stays unused
until that lands.
"""

import re
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.device import Device
from src.models.enums import DeviceStatus, FindingSeverity, FindingState, JobStatus, UserRole
from src.security import UserScope, get_current_scope
from src.services import auth_service, device_service, finding_service, job_service, policy_service
from src.templating import templates

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

PAGE_SIZE = 8
DEVICE_STATUS_FETCH_CAP = 200  # see module docstring: status filter is applied in Python


def _role_label(role: UserRole) -> str:
    return "Super admin" if role == UserRole.SUPER_ADMIN else "Network admin"


def _initials(email: str) -> str:
    local = email.split("@")[0]
    parts = [p for p in re.split(r"[._\-+]+", local) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return local[:2].upper() if len(local) >= 2 else (local[:1].upper() or "?")


async def _nav_context(db: AsyncSession, scope: UserScope) -> dict:
    user = await auth_service.get_user_by_id(db, scope.user_id)
    email = user.email if user else "?"
    return {"scope_role_label": _role_label(scope.role), "scope_initials": _initials(email)}


def _device_status_key(
    device: Device, *, pending_reboot_ids: set[uuid.UUID], open_by_device: dict[uuid.UUID, int]
) -> str:
    """Combines three real signals into the compliance-ish badge the
    mockups show — see module docstring."""
    effective = device_service.compute_effective_status(device)
    if effective == DeviceStatus.OFFLINE_SUSPECTED:
        return "offline"
    if device.device_id in pending_reboot_ids:
        return "pending_reboot"
    if open_by_device.get(device.device_id, 0) > 0:
        return "noncompliant"
    return "compliant"


@router.get("", response_class=HTMLResponse)
async def overview(
    request: Request,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    devices = await device_service.list_devices(db, scope.tenant_id)
    open_by_severity = await finding_service.count_open_by_severity(db, scope.tenant_id)
    open_by_device = await finding_service.count_open_by_device(db, scope.tenant_id)
    pending_reboot_ids = await job_service.devices_with_pending_reboot(db, scope.tenant_id)
    in_progress_by_type = await job_service.count_in_progress_by_type(db, scope.tenant_id)
    top_findings = await finding_service.list_findings(
        db, scope.tenant_id, state=FindingState.OPEN, limit=5
    )
    recent_jobs = await job_service.list_jobs(db, scope.tenant_id, limit=3)

    devices_by_id = {d.device_id: d for d in devices}
    status_keys = {
        d.device_id: _device_status_key(
            d, pending_reboot_ids=pending_reboot_ids, open_by_device=open_by_device
        )
        for d in devices
    }
    online_count = sum(
        1 for d in devices if device_service.compute_effective_status(d) == DeviceStatus.ONLINE
    )
    offline_24h_count = sum(1 for key in status_keys.values() if key == "offline")
    compliant_count = sum(1 for key in status_keys.values() if key == "compliant")
    total = len(devices)
    compliance_rate = round((compliant_count / total) * 100) if total else 0

    severity_total = sum(open_by_severity.values()) or 1
    severity_pct = {
        sev: round((open_by_severity.get(sev, 0) / severity_total) * 100)
        for sev in (
            FindingSeverity.CRITICAL,
            FindingSeverity.HIGH,
            FindingSeverity.MEDIUM,
            FindingSeverity.LOW,
        )
    }

    jobs_in_progress_total = sum(in_progress_by_type.values())

    context = {
        "request": request,
        "active_nav": "overview",
        **await _nav_context(db, scope),
        "devices_online": online_count,
        "devices_total": total,
        "devices_offline_24h": offline_24h_count,
        "compliance_rate": compliance_rate,
        "compliant_count": compliant_count,
        "open_by_severity": open_by_severity,
        "severity_pct": severity_pct,
        "jobs_in_progress_total": jobs_in_progress_total,
        "in_progress_by_type": in_progress_by_type,
        "top_findings": top_findings,
        "devices_by_id": devices_by_id,
        "recent_jobs": recent_jobs,
    }
    return templates.TemplateResponse(request, "dashboard/overview.html", context)


async def _devices_context(
    db: AsyncSession, scope: UserScope, *, q: str | None, status: str | None, limit: int
) -> dict:
    open_by_device = await finding_service.count_open_by_device(db, scope.tenant_id)
    pending_reboot_ids = await job_service.devices_with_pending_reboot(db, scope.tenant_id)

    if status and status != "all":
        # Derived status isn't a SQL column — filter in Python over a
        # capped batch. Fine at this project's current scale; a real
        # persisted compliance_state column would be the fix at fleet
        # scale, which is exactly what device_compliance_state is for
        # once the agent-side compliance-check slice populates it.
        candidates = await device_service.list_devices(
            db, scope.tenant_id, search=q, limit=DEVICE_STATUS_FETCH_CAP
        )
        matching = [
            d
            for d in candidates
            if _device_status_key(
                d, pending_reboot_ids=pending_reboot_ids, open_by_device=open_by_device
            )
            == status
        ]
        total = len(matching)
        devices = matching[:limit]
    else:
        devices = await device_service.list_devices(db, scope.tenant_id, search=q, limit=limit)
        total = await device_service.count_devices(db, scope.tenant_id, search=q)

    rows = [
        {
            "device": d,
            "status_key": _device_status_key(
                d, pending_reboot_ids=pending_reboot_ids, open_by_device=open_by_device
            ),
            "open_findings": open_by_device.get(d.device_id, 0),
        }
        for d in devices
    ]
    return {
        "rows": rows,
        "shown": len(rows),
        "total": total,
        "has_more": len(rows) < total,
        "next_limit": limit + PAGE_SIZE,
        "q": q or "",
        "status": status or "all",
    }


@router.get("/devices", response_class=HTMLResponse)
async def devices_page(
    request: Request,
    q: str | None = None,
    status: str | None = None,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    table_ctx = await _devices_context(db, scope, q=q, status=status, limit=PAGE_SIZE)
    context = {
        "request": request,
        "active_nav": "devices",
        **await _nav_context(db, scope),
        **table_ctx,
    }
    return templates.TemplateResponse(request, "dashboard/devices.html", context)


@router.get("/devices/table", response_class=HTMLResponse)
async def devices_table(
    request: Request,
    q: str | None = None,
    status: str | None = None,
    limit: int = PAGE_SIZE,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    table_ctx = await _devices_context(db, scope, q=q, status=status, limit=limit)
    return templates.TemplateResponse(
        request, "dashboard/_partials/devices_table.html", {"request": request, **table_ctx}
    )


@router.get("/policies", response_class=HTMLResponse)
async def policies_page(
    request: Request,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    policies = await policy_service.list_policies(db, scope.tenant_id)
    context = {
        "request": request,
        "active_nav": "policies",
        **await _nav_context(db, scope),
        "policies": policies,
    }
    return templates.TemplateResponse(request, "dashboard/policies.html", context)


async def _findings_context(
    db: AsyncSession,
    scope: UserScope,
    *,
    q: str | None,
    severity: str | None,
    state: str,
    limit: int,
) -> dict:
    severity_enum = FindingSeverity(severity) if severity else None
    state_enum = FindingState(state)

    findings = await finding_service.list_findings(
        db, scope.tenant_id, state=state_enum, severity=severity_enum, search=q, limit=limit
    )
    total = await finding_service.count_findings(
        db, scope.tenant_id, state=state_enum, severity=severity_enum, search=q
    )
    open_by_severity = await finding_service.count_open_by_severity(db, scope.tenant_id)
    devices = await device_service.list_devices(db, scope.tenant_id)
    devices_by_id = {d.device_id: d for d in devices}

    return {
        "findings": findings,
        "devices_by_id": devices_by_id,
        "shown": len(findings),
        "total": total,
        "has_more": len(findings) < total,
        "next_limit": limit + PAGE_SIZE,
        "q": q or "",
        "severity": severity or "",
        "state": state,
        "open_by_severity": open_by_severity,
    }


@router.get("/findings", response_class=HTMLResponse)
async def findings_page(
    request: Request,
    q: str | None = None,
    severity: str | None = None,
    state: str = "OPEN",
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    table_ctx = await _findings_context(
        db, scope, q=q, severity=severity, state=state, limit=PAGE_SIZE
    )
    context = {
        "request": request,
        "active_nav": "findings",
        **await _nav_context(db, scope),
        **table_ctx,
    }
    return templates.TemplateResponse(request, "dashboard/findings.html", context)


@router.get("/findings/table", response_class=HTMLResponse)
async def findings_table(
    request: Request,
    q: str | None = None,
    severity: str | None = None,
    state: str = "OPEN",
    limit: int = PAGE_SIZE,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    table_ctx = await _findings_context(db, scope, q=q, severity=severity, state=state, limit=limit)
    return templates.TemplateResponse(
        request, "dashboard/_partials/findings_table.html", {"request": request, **table_ctx}
    )


@router.get("/jobs", response_class=HTMLResponse)
async def jobs_page(
    request: Request,
    status: str | None = None,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    status_enum = JobStatus(status) if status else None
    jobs = await job_service.list_jobs(db, scope.tenant_id, status=status_enum, limit=PAGE_SIZE)
    total = await job_service.count_jobs(db, scope.tenant_id, status=status_enum)
    devices = await device_service.list_devices(db, scope.tenant_id)
    devices_by_id = {d.device_id: d for d in devices}

    context = {
        "request": request,
        "active_nav": "jobs",
        **await _nav_context(db, scope),
        "jobs": jobs,
        "devices_by_id": devices_by_id,
        "shown": len(jobs),
        "total": total,
        "status": status or "",
    }
    return templates.TemplateResponse(request, "dashboard/jobs.html", context)
