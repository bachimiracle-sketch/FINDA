"""Compliance/audit endpoints and NDPA/GDPR/SOC2 report generation.
Deferred to Phase 3 tail / Phase 4 — see ARCHITECTURE.md §9."""

from fastapi import APIRouter

router = APIRouter(prefix="/compliance", tags=["compliance"])
