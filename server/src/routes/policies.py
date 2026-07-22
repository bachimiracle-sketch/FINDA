"""Policy CRUD, rule mapping, device assignment. Every operation goes
through src.services.policy_service — no second implementation anywhere
(v1's duplicated policy-CRUD defect; see ARCHITECTURE.md §5/§10).
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.models.enums import PolicyRuleMode, PolicyScope
from src.models.policy import Policy
from src.security import UserScope, get_current_scope
from src.services import policy_service

router = APIRouter(prefix="/policies", tags=["policies"])


class PolicyRuleRequest(BaseModel):
    check_type: str
    mode: PolicyRuleMode
    parameters: dict | None = None


class PolicyRuleResponse(BaseModel):
    rule_id: str
    check_type: str
    mode: PolicyRuleMode
    parameters: dict | None


class CreatePolicyRequest(BaseModel):
    name: str
    description: str | None = None
    scope: PolicyScope = PolicyScope.DEVICE
    group_id: uuid.UUID | None = None
    rules: list[PolicyRuleRequest] = []


class PolicyResponse(BaseModel):
    policy_id: str
    name: str
    description: str | None
    scope: PolicyScope
    group_id: str | None
    rules: list[PolicyRuleResponse]


class AssignPolicyRequest(BaseModel):
    device_id: uuid.UUID


def _to_response(policy: Policy) -> PolicyResponse:
    return PolicyResponse(
        policy_id=str(policy.policy_id),
        name=policy.name,
        description=policy.description,
        scope=policy.scope,
        group_id=str(policy.group_id) if policy.group_id else None,
        rules=[
            PolicyRuleResponse(
                rule_id=str(r.rule_id),
                check_type=r.check_type,
                mode=r.mode,
                parameters=r.parameters,
            )
            for r in policy.rules
        ],
    )


@router.post("", response_model=PolicyResponse)
async def create_policy(
    body: CreatePolicyRequest,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> PolicyResponse:
    try:
        policy = await policy_service.create_policy(
            db,
            tenant_id=scope.tenant_id,
            name=body.name,
            description=body.description,
            scope=body.scope,
            group_id=body.group_id,
            rules=[r.model_dump() for r in body.rules],
        )
    except policy_service.PolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_response(policy)


@router.get("", response_model=list[PolicyResponse])
async def list_policies(
    scope: UserScope = Depends(get_current_scope), db: AsyncSession = Depends(get_db_session)
) -> list[PolicyResponse]:
    policies = await policy_service.list_policies(db, scope.tenant_id)
    return [_to_response(p) for p in policies]


@router.get("/{policy_id}", response_model=PolicyResponse)
async def get_policy(
    policy_id: uuid.UUID,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> PolicyResponse:
    policy = await policy_service.get_policy(db, policy_id, scope.tenant_id)
    if policy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    return _to_response(policy)


@router.post("/{policy_id}/assign")
async def assign_policy(
    policy_id: uuid.UUID,
    body: AssignPolicyRequest,
    scope: UserScope = Depends(get_current_scope),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    try:
        assignment = await policy_service.assign_policy(
            db, tenant_id=scope.tenant_id, policy_id=policy_id, device_id=body.device_id
        )
    except policy_service.PolicyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except policy_service.PolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"assignment_id": str(assignment.assignment_id)}
