"""HMAC-signed provisioning codes + the enrollment handshake, carried
forward from v1's `tenant_binding.py` design (ARCHITECTURE.md §2/§6 — that
part of v1 was sound). A provisioning code is a base64url JSON blob
`{v, tid, key, sig}`; `sig` is an HMAC-SHA256 over the other fields using
`settings.provisioning_signing_key`, so the agent can carry the code without
being able to forge or tamper with it — only the server can mint one.

The enrollment key itself (`key`) is single-use and hashed at rest, like a
device token. Everything here is server-side; the agent runner that
consumes a provisioning code is Phase 3.
"""

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.models.device import Device
from src.models.enrollment_key import EnrollmentKey
from src.models.enums import EnrollmentKeyStatus
from src.repositories import device_repository, enrollment_key_repository
from src.security import hash_token

PROVISIONING_CODE_VERSION = 1


class EnrollmentError(Exception):
    """Any reason a provisioning code/enrollment key must be rejected."""


def _sign(tenant_id: uuid.UUID, key_value: str) -> str:
    settings = get_settings()
    message = f"{PROVISIONING_CODE_VERSION}|{tenant_id}|{key_value}".encode()
    return hmac.new(
        settings.provisioning_signing_key.encode(), message, hashlib.sha256
    ).hexdigest()


def build_provisioning_code(tenant_id: uuid.UUID, key_value: str) -> str:
    payload = {
        "v": PROVISIONING_CODE_VERSION,
        "tid": str(tenant_id),
        "key": key_value,
        "sig": _sign(tenant_id, key_value),
    }
    raw = json.dumps(payload).encode()
    return base64.urlsafe_b64encode(raw).decode()


def _decode_provisioning_code(code: str) -> tuple[uuid.UUID, str]:
    try:
        raw = base64.urlsafe_b64decode(code.encode())
        payload = json.loads(raw)
        tenant_id = uuid.UUID(payload["tid"])
        key_value = str(payload["key"])
        sig = str(payload["sig"])
    except Exception as exc:
        raise EnrollmentError("malformed provisioning code") from exc

    if not hmac.compare_digest(sig, _sign(tenant_id, key_value)):
        raise EnrollmentError("invalid provisioning code signature")
    return tenant_id, key_value


async def create_enrollment_key(
    session: AsyncSession, tenant_id: uuid.UUID, ttl: timedelta
) -> tuple[EnrollmentKey, str]:
    key_value = secrets.token_urlsafe(24)
    expires_at = datetime.now(UTC) + ttl
    row = await enrollment_key_repository.create(
        session, tenant_id=tenant_id, key_hash=hash_token(key_value), expires_at=expires_at
    )
    await session.commit()
    code = build_provisioning_code(tenant_id, key_value)
    return row, code


async def enroll_device(
    session: AsyncSession, provisioning_code: str, hostname: str, os_version: str | None
) -> tuple[Device, str]:
    tenant_id, key_value = _decode_provisioning_code(provisioning_code)

    enrollment_key = await enrollment_key_repository.get_by_hash(session, hash_token(key_value))
    if enrollment_key is None or enrollment_key.tenant_id != tenant_id:
        raise EnrollmentError("unknown enrollment key")
    if enrollment_key.status != EnrollmentKeyStatus.ACTIVE:
        raise EnrollmentError("enrollment key already used or revoked")
    if enrollment_key.expires_at < datetime.now(UTC):
        raise EnrollmentError("enrollment key expired")

    device_token = secrets.token_urlsafe(32)
    device = await device_repository.create(
        session,
        tenant_id=enrollment_key.tenant_id,
        hostname=hostname,
        os_version=os_version,
        token_hash=hash_token(device_token),
    )
    await enrollment_key_repository.mark_used(session, enrollment_key, device.device_id)
    await session.commit()
    return device, device_token
