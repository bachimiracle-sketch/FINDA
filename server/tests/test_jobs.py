"""Job lifecycle: create -> claim -> update, the claim step actually being
enforced, and the concurrent-claim race condition specifically — this is
the fix for v1's actual runner, which never called a claim step at all
(see ARCHITECTURE.md §5/§9)."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from src.db.session import async_session_factory
from src.models.enums import JobStatus, JobType, UserRole
from src.repositories import job_repository
from src.services import job_service


async def _login(client: AsyncClient, email: str, password: str) -> str:
    response = await client.post("/auth/login", json={"email": email, "password": password})
    return response.json()["access_token"]


async def _create_job_via_api(client: AsyncClient, admin_token: str, device_id: str) -> str:
    response = await client.post(
        "/jobs",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"device_id": device_id, "type": "SCAN", "payload": {"note": "test"}},
    )
    assert response.status_code == 200
    return response.json()["job_id"]


async def test_create_and_get_job(client: AsyncClient, user_factory, device_factory) -> None:
    tenant, _user = await user_factory(
        email="job-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, _device_token = await device_factory(tenant=tenant)
    admin_token = await _login(client, "job-admin@example.com", "pw")

    job_id = await _create_job_via_api(client, admin_token, device_id)

    response = await client.get(
        f"/jobs/{job_id}", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["type"] == "SCAN"


async def test_agent_sees_pending_job_and_claims_it(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="job-flow-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant)
    admin_token = await _login(client, "job-flow-admin@example.com", "pw")

    job_id = await _create_job_via_api(client, admin_token, device_id)
    device_headers = {"Authorization": f"Bearer {device_token}"}

    pending = await client.get("/agents/jobs/pending", headers=device_headers)
    assert pending.status_code == 200
    assert pending.json()["job"]["job_id"] == job_id

    claim = await client.post(
        "/agents/jobs/claim", headers=device_headers, json={"job_id": job_id}
    )
    assert claim.status_code == 200


async def test_second_claim_on_already_claimed_job_fails(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="reclaim-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant)
    admin_token = await _login(client, "reclaim-admin@example.com", "pw")
    job_id = await _create_job_via_api(client, admin_token, device_id)
    device_headers = {"Authorization": f"Bearer {device_token}"}

    first = await client.post("/agents/jobs/claim", headers=device_headers, json={"job_id": job_id})
    assert first.status_code == 200

    second = await client.post(
        "/agents/jobs/claim", headers=device_headers, json={"job_id": job_id}
    )
    assert second.status_code == 409


async def test_update_status_rejected_before_claim(
    client: AsyncClient, user_factory, device_factory
) -> None:
    """A job must be CLAIMED before its status can move to
    RUNNING/SUCCESS/FAILED — v1's actual agent runner skipped this
    entirely."""
    tenant, _user = await user_factory(
        email="preclaim-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant)
    admin_token = await _login(client, "preclaim-admin@example.com", "pw")
    job_id = await _create_job_via_api(client, admin_token, device_id)
    device_headers = {"Authorization": f"Bearer {device_token}"}

    response = await client.post(
        "/agents/jobs/update",
        headers=device_headers,
        json={"job_id": job_id, "status": "RUNNING"},
    )
    assert response.status_code == 409


async def test_full_lifecycle_claim_running_success(
    client: AsyncClient, user_factory, device_factory
) -> None:
    tenant, _user = await user_factory(
        email="lifecycle-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, device_token = await device_factory(tenant=tenant)
    admin_token = await _login(client, "lifecycle-admin@example.com", "pw")
    job_id = await _create_job_via_api(client, admin_token, device_id)
    device_headers = {"Authorization": f"Bearer {device_token}"}

    assert (
        await client.post("/agents/jobs/claim", headers=device_headers, json={"job_id": job_id})
    ).status_code == 200
    assert (
        await client.post(
            "/agents/jobs/update",
            headers=device_headers,
            json={"job_id": job_id, "status": "RUNNING"},
        )
    ).status_code == 200
    final = await client.post(
        "/agents/jobs/update",
        headers=device_headers,
        json={"job_id": job_id, "status": "SUCCESS", "message": "done"},
    )
    assert final.status_code == 200

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    read_back = await client.get(f"/jobs/{job_id}", headers=admin_headers)
    body = read_back.json()
    assert body["status"] == "SUCCESS"
    assert body["last_message"] == "done"


async def test_concurrent_claim_only_one_succeeds(
    client: AsyncClient, user_factory, device_factory
) -> None:
    """The actual race condition: two claim attempts on the same job at
    (approximately) the same instant, using two independent DB
    sessions/connections so they genuinely race at the database level
    rather than serializing on a shared connection. Exactly one must
    succeed."""
    tenant, _user = await user_factory(
        email="race-admin@example.com", password="pw", role=UserRole.NETWORK_ADMIN
    )
    _tenant, device_id, _device_token = await device_factory(tenant=tenant)
    admin_token = await _login(client, "race-admin@example.com", "pw")
    job_id_str = await _create_job_via_api(client, admin_token, device_id)
    job_id = uuid.UUID(job_id_str)
    device_uuid = uuid.UUID(device_id)

    async def _attempt_claim():
        async with async_session_factory() as session:
            return await job_service.claim_job(session, job_id, device_uuid)

    results = await asyncio.gather(_attempt_claim(), _attempt_claim(), return_exceptions=True)

    successes = [r for r in results if not isinstance(r, Exception)]
    failures = [r for r in results if isinstance(r, Exception)]

    assert len(successes) == 1
    assert len(failures) == 1
    assert isinstance(failures[0], job_service.JobNotClaimableError)


async def test_prune_routine_jobs_removes_only_old_finished_jobs(
    client: AsyncClient, user_factory, device_factory, db_session
) -> None:
    tenant, _sa_user = await user_factory(
        email="prune-super-admin@example.com", password="pw", role=UserRole.SUPER_ADMIN
    )
    _tenant, device_id, _device_token = await device_factory(tenant=tenant)
    device_uuid = uuid.UUID(device_id)

    old_finished = await job_repository.create(
        db_session,
        tenant_id=tenant.tenant_id,
        device_id=device_uuid,
        job_type=JobType.SCAN,
        payload=None,
    )
    recent_finished = await job_repository.create(
        db_session,
        tenant_id=tenant.tenant_id,
        device_id=device_uuid,
        job_type=JobType.SCAN,
        payload=None,
    )
    old_pending_reboot = await job_repository.create(
        db_session,
        tenant_id=tenant.tenant_id,
        device_id=device_uuid,
        job_type=JobType.PATCH,
        payload=None,
    )
    await db_session.commit()

    old_cutoff = datetime.now(UTC) - timedelta(days=30)
    for job, target_status in (
        (old_finished, JobStatus.SUCCESS),
        (old_pending_reboot, JobStatus.PENDING_REBOOT),
    ):
        job.status = target_status
        job.created_at = old_cutoff
    recent_finished.status = JobStatus.SUCCESS
    await db_session.commit()

    admin_token = await _login(client, "prune-super-admin@example.com", "pw")
    response = await client.post(
        "/jobs/prune-routine", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert response.status_code == 200
    assert response.json()["deleted"] >= 1

    async with async_session_factory() as session:
        assert await job_repository.get_by_id_any_tenant(session, old_finished.job_id) is None
        recent = await job_repository.get_by_id_any_tenant(session, recent_finished.job_id)
        assert recent is not None
        # PENDING_REBOOT is excluded from pruning even when old — it still
        # needs another action, see ARCHITECTURE.md §11.
        pending_reboot = await job_repository.get_by_id_any_tenant(
            session, old_pending_reboot.job_id
        )
        assert pending_reboot is not None
