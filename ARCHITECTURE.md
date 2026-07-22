# AVPCM-ZT v2 — Architecture (Phase 0 Blueprint)

Status: **proposed, pending review**. Nothing in this document has been scaffolded yet, per CLAUDE.md's Phase 0 gate. Once approved, Phase 1 (scaffold) begins.

This document is informed by a full read of the v1 reference implementation at `C:\Users\CYBERBACH\Documents\avpcm-zt` — not just its docs, but the actual running code (`app.py`, `routes/`, `services/`, `agent/`) — since in several places the code diverges from what v1's own docs describe. Divergences are called out explicitly below where they change a v2 decision.

---

## 1. Overview

AVPCM-ZT gives a security/IT team continuous vulnerability discovery, patch compliance, and audit-ready reporting across a fleet of Windows endpoints, without requiring inbound network access to those devices.

Three components, same topology as v1 (this part of v1's design is sound and carries forward unchanged):

- **Agent** — runs on each endpoint. Always initiates contact with the server (poll-based); never accepts inbound connections. Works behind NAT/corporate firewalls by design — this is the "Zero Trust" half of the name.
- **Server** — the only component that touches the database. Authenticates agents, stores all state, issues jobs, serves both the agent-facing API and the admin dashboard.
- **Admin dashboard** — server-rendered pages served by the same FastAPI app. Talks only to the server's own service layer (in-process), never directly to agents or the database.

```
Agent --enroll/heartbeat/scan results--> Server --> Postgres
Agent <--poll for jobs / job response-- Server
Admin (browser) <--HTML/HTMX--> Server (dashboard routes) --> services --> repositories --> Postgres
```

---

## 2. Tech stack decisions

| Area | Decision | Rationale |
|---|---|---|
| Language / framework | Python 3.12+, FastAPI, **async** route handlers throughout | v1 was fully sync (psycopg2, blocking SQLAlchemy). Agents poll every few seconds each; at fleet scale that's a high volume of short-lived concurrent requests. Async gives real I/O concurrency instead of FastAPI's sync-route thread pool. |
| Database | PostgreSQL only — dev via Docker Compose, no SQLite fallback anywhere | v1 mixed dialects: `dashboard.py` used SQLite's `datetime('now', '-60 days')`, `jobs.py` used SQLite's `json_extract()`, while other files used Postgres-only `NOW()`, `EXTRACT(EPOCH FROM ...)`, `ON CONFLICT`. Committing to one dialect end-to-end removes an entire class of "works on my SQLite, breaks in prod" bugs. |
| DB access | SQLAlchemy 2.0 async engine + `asyncpg`, **declarative ORM models** — not raw `text()` strings | v1 had SQLAlchemy + Alembic available but overwhelmingly used raw `sqlalchemy.text()` SQL, including f-string-interpolated fragments (`routes/dashboard.py`: `f"AND {alias}.group_id = '{scope.group_id}'"`, repeated ~10 times, plus the identical pattern in `services/auth_service.py`'s `UserScope`). ORM + bound parameters removes SQL-injection-shaped code by construction, and Alembic can autogenerate migrations from model diffs instead of hand-written DDL. |
| Migrations | Alembic only, autogenerate-driven | v1 had **five** separate, overlapping DB setup/migration scripts (`init_db.py`, `migrate.py`, `db_migrate.py`, `reset_db.py`, `fix_session.py`), several re-adding columns Alembic's own migrations already added. One path, no exceptions. |
| Dependency management | **uv**, single `uv.lock`, no committed virtualenvs | v1 had two full venvs (`.venv/`, `server-api/venv/`) committed inside the project tree. uv is fast, single-binary, and manages the Python version + venv + lockfile together. |
| Templating | Jinja2 + `static/` for CSS/JS; dashboard interactivity via **HTMX** (server renders partials, HTMX swaps them in) | v1 embedded 15+ full HTML/CSS/JS pages as Python f-strings directly in `app.py` (3,760 lines total), including a shared multi-hundred-line `BASE_STYLES` CSS blob spliced into every page, and literal `{{`/`}}` escaping headaches for inline JS. HTMX avoids re-introducing v1's other pattern too — a separate `/api/dashboard/*` JSON API that the hand-written dashboard JS had to be kept in sync with by hand. |
| Auth (admin) | Argon2id via `argon2-cffi` (`time_cost=2`, `memory_cost=65536` — v1's actual params, which were correct), PyJWT access/refresh tokens | Keep what worked. Do **not** carry forward `services/group_service.py`'s `reset_user_password()`, which used unsalted `hashlib.sha256` — a real, exploitable inconsistency with the rest of v1's auth. |
| Auth (agent) | Opaque bearer device token issued at enrollment, HMAC-signed provisioning codes (v1's `tenant_binding.py` design was sound) | Carry forward the provisioning-code + tenant-pinning design; see Agent section for the token-storage fix. |
| Secrets | Environment variables only, `.env` gitignored, `.env.example` committed with placeholders, **startup fails loudly** if a required secret is missing | v1 shipped a hardcoded fallback admin password (`Admin@1234!` in `auth_service.py`), a hardcoded JWT secret fallback (`change-me-in-production-use-strong-key` in `token_service.py`), and a hardcoded HMAC key fallback (`change-me-in-production-avpcm-zt` in `dashboard.py`) — every install that forgot to set an env var got the same well-known secrets. |
| Rate limiting | slowapi, carried forward | Was already reasonable in v1. |
| Background jobs / cache | Redis + RQ, built **last**, must degrade gracefully when Redis is unavailable | Per CLAUDE.md's explicit instruction. Also fixes a real v1 bug: `redis`/`rq` were imported and used (`app.py` lifespan calls `CacheService.init_redis`, `BackgroundJobService.init_queue`) but never listed in `requirements.txt` — dependency drift that would break a clean install. |
| Testing | pytest, `httpx.AsyncClient` against the ASGI app | Matches the async stack. |
| CI | GitHub Actions: lint (ruff) + type check + pytest, on every push | Per CLAUDE.md. |
| Agent runtime deps | Stdlib + `requests` only for the core loop; `pywin32` optional/guarded, used solely by the Windows Service wrapper | This is v1's **actual** dependency footprint (not the richer one `agent-brief.md` implies) — it's a deliberate strength, not a gap. All Windows-specific inspection is done by shelling out to PowerShell (`Get-CimInstance`, COM objects like `Microsoft.Update.Session`) rather than binding WMI/COM directly in Python, keeping the agent installable with almost nothing. Keep this. |

---

## 3. Folder structure

```
avpcm-zt-v2/
  server/
    src/
      main.py              # app factory, lifespan, middleware wiring — no routes here
      config.py             # pydantic-settings; fails fast on missing required secrets
      security.py            # shared auth dependencies: UserScope, get_current_scope
                              # (401 on missing/invalid token, no fail-open),
                              # require_super_admin, get_current_device, hash_token —
                              # added in Phase 2, not in the original sketch below
      db/
        session.py           # async engine/session factory
        base.py               # declarative Base
      models/                # ORM models, one file per aggregate:
                              #   tenant.py, user.py, device.py, device_group.py,
                              #   enrollment_key.py, policy.py, job.py, finding.py,
                              #   device_compliance_state.py, audit_log.py
      repositories/          # ONLY layer that touches SQL/ORM queries, one per aggregate
      services/              # business logic, calls repositories:
                              #   device_service, policy_service, job_service,
                              #   finding_service, auth_service, token_service,
                              #   tenant_service, enrollment_service, nvd_sync_service,
                              #   eol_service, ndpa_report_service, ...
      routes/                # FastAPI routers — HTTP concerns only, call services.
                              # Every endpoint goes through a router; nothing registered
                              # directly on `app` (v1 had ~30 endpoints inline in app.py).
                              # auth.py (login/refresh/logout/me) is its own router,
                              # added in Phase 2 — not folded into dashboard.py.
      middleware/             # tenant context, security headers, request logging —
                              # defined once, not re-implemented per route.
                              # tenant_context.py decodes the JWT once per request and
                              # attaches request.state.user_scope; it never blocks a
                              # request itself — src/security.py:get_current_scope is
                              # what actually enforces 401 on routes that need it.
      schemas/                # Pydantic request/response models
      templates/               # Jinja2 templates + HTMX partials
      static/                  # CSS/JS
    alembic/
    tests/
  agent/
    agent_runner.py           # main loop
    api_client.py              # HTTP client, retry/backoff with jitter (v1 had none)
    checks/                    # one module per compliance check
    executors/                 # scan/patch/verify executors + dispatcher
    tests/
  docs/                        # architecture.md, threat-model.md, carried forward + updated
  infra/                       # docker-compose.yml (Postgres + server, dev), Dockerfile(s)
  .github/workflows/ci.yml
  .env.example
  pyproject.toml
  uv.lock
```

Explicitly **not** present, by design: no `ui_patch.py`/`responsive_fix.py`/`ui_quality_fix.py`-style scripts that string-replace chunks of a source file after the fact (v1 had three of these — a direct symptom of `app.py` being too unwieldy to edit normally); no duplicate migration scripts; no committed `.venv`.

---

## 4. Data model

Core tables, carried forward from v1's schema (recovered from `claude-ready.md` and the Alembic migration sequence) with the fixes noted:

| Table | Key fields | Notes |
|---|---|---|
| `tenants` | `tenant_id` (PK), `name`, quota fields | `tenant_id` present on every tenant-scoped table **from the first migration** — v1 added multi-tenancy in migration 002 plus a dedicated `tenant_isolation_migration.py` retrofit script. v2 avoids that rework entirely. |
| `users` | `user_id`, `tenant_id`, `email`, `password_hash`, `role` (`SUPER_ADMIN`\|`NETWORK_ADMIN`), `group_id` | |
| `devices` | `device_id`, `tenant_id`, `hostname`, `ip_address`, `os_version`, `agent_version`, `status`, `last_seen`, `group_id` | |
| `device_groups` | `group_id`, `tenant_id`, `parent_group_id` (self-FK), `name` | Hierarchy kept flat (parent/child only) for MVP — see scope section. |
| `enrollment_keys` | `key_id`, `tenant_id`, `enrollment_key`, `status`, `group_id`, `expires_at` | Single-use, as in v1. |
| `policies` | `policy_id`, `tenant_id`, `name`, `description`, `scope`, `group_id`, `status` | |
| `policy_rules` | `rule_id`, `policy_id` (FK), `check_type`, `mode` (`assess`\|`enforce`), `parameters` (JSON) | |
| `policy_assignments` | `assignment_id`, `policy_id` (FK), `device_id` (FK) | |
| `device_compliance_state` | `device_id` (PK/FK), `policy_id`, `overall_status`, `last_checked_at` | `overall_status` ∈ `COMPLIANT`\|`PARTIALLY_COMPLIANT`\|`NON_COMPLIANT` (v1's actual `calculate_overall_status` logic — keep it, it's sound). |
| `jobs` | `job_id`, `tenant_id`, `device_id`, `parent_job_id` (self-FK), `type`, `status`, `payload` (JSON), `created_at`, `completed_at`, `last_message` | `type` ∈ `SCAN`\|`PATCH`\|`VERIFY`\|`REMEDIATE`. Software inventory reporting is a direct `POST /agents/inventory` call, not a job type — it only touches the `devices` row, no job bookkeeping needed. `status` gains a first-class `PENDING_REBOOT` value (v1 never implemented this despite the brief calling for it — only free-text mentions in `message` strings), enforced via an atomic claim step (`job_repository.claim`) so a job can never skip straight from `PENDING` to `RUNNING`/`SUCCESS`/`FAILED` the way v1's actual runner did. |
| `findings` | `finding_id`, `device_id`, `cve`, `severity`, `cvss`, `title`, `evidence`, `recommended_fix`, `state`, SLA-clock fields | |
| `audit_logs` | `log_id`, `tenant_id`, `user_id`, `action`, `detail`, `created_at` | |

**Tenant scoping mechanism**: a single shared FastAPI dependency (or SQLAlchemy query filter applied in the repository layer) injects the tenant/group filter into every query. This replaces v1's per-route string interpolation — `routes/dashboard.py`'s `_gf()` helper built `f"AND {alias}.group_id = '{scope.group_id}'"` and spliced it into `text()` calls roughly ten times across the file, and `services/auth_service.py`'s `UserScope.device_filter`/`group_filter` did the same. Not immediately exploitable in v1 (values were server-generated UUIDs) but it's the exact shape of a SQL-injection bug and is defined once, not ten times.

---

## 5. API surface

Grouped by router — v1's resource grouping is sound and carries forward almost unchanged:

- **`/auth/*`** — `login`, `refresh`, `logout`, `me`. Added in Phase 2, not in the original sketch below — see the Phase 2 note in §3.
- **`/agents/*`** — device-token authenticated (except `/enroll`, which is enrollment-key + HMAC-signature authenticated). `enroll`, `validate-tenant`, `heartbeat`, `inventory`, `jobs/pending`, `jobs/claim`, `jobs/update`.
- **`/policies/*`** — `create` (`POST /policies`), `list` (`GET /policies`), `get` (`GET /policies/{id}`), `assign` (`POST /policies/{id}/assign`). `compliance/report` lands with the agent-side compliance-check slice.
- **`/jobs/*`** — `create` (`POST /jobs`), `get` (`GET /jobs/{id}`), `prune-routine` (`POST /jobs/prune-routine`, SUPER_ADMIN, manual trigger for the §11 retention policy). `generate-remediation`/`grouped`/`sub-jobs` land with findings-driven remediation, a later slice.
- **`/scans/*`** — `report` (agent-facing, creates findings).
- **`/findings/*`** — `list` (`GET /findings`, optional `?device_id=`), `get` (`GET /findings/{id}`). Not in the original sketch below — added in this slice for the same reason `/auth/*` was added in Phase 2: a small, clearly-scoped JSON read path the dashboard slice will call through the same `finding_service` functions rather than inventing a second one once HTMX partials exist.
- **`/dashboard/*`** — admin-session authenticated, renders Jinja2/HTMX pages and partials for devices, policies, findings, jobs, groups, users, audit log. Still untouched — lands as its own slice.
- **`/tenants/*`** — `me`, `{id}`, create/update (SUPER_ADMIN only), `{id}/usage`.
- **`/compliance/*`** — audit, retention policy, GDPR/SOC2/NDPA reports (deferred — see scope), `/metrics` (deferred).
- **`/health*`** — `health`, `health/live`, `health/ready`, `diagnostics` (super-admin only).

Fixes relative to v1's actual behavior:

- **One implementation per operation.** v1 had duplicated policy-CRUD logic: `services/policy_service.py:create_policy()` (used by `/policies/create`, takes an explicit rules list) versus `routes/dashboard.py:create_policy_ui()` (used by `/dashboard/policies/create`, inserts different columns and *infers* the check type from a name/keyword map) — two independently-drifting code paths for the same feature. In v2, `/dashboard/*` calls the exact same service functions as the JSON-facing routers; there is no second implementation anywhere.
- **No fail-open auth.** v1's `routes/dashboard.py:_get_scope()` returned a fabricated `SUPER_ADMIN`/`system` scope whenever no cookie/header token was present, instead of rejecting the request. Every dashboard route in v2 requires a valid session and returns 401 on anything else.
- **A real claim step.** v1's documented protocol includes `POST /agents/jobs/claim`, but the actual `agent_runner.py` main loop never calls it — it goes straight from "pending" to execution. v2 enforces the claim step server-side (a job must be `CLAIMED` before an `update` to `RUNNING`/`SUCCESS`/`FAILED` is accepted), closing a real race window where two agents (or a replayed request) could execute the same job.
- **Routing discipline.** v1 registered ~30 endpoints directly on `app` in `app.py` (auth pages, admin HTML pages, groups/users JSON API) rather than through an `APIRouter`. v2 routes everything, no exceptions — this is also what makes the Jinja2/HTMX split in section 2 practical.

---

## 6. Agent design

Keep v1's actual (not aspirational) design — a flat, function-keyed check registry beat the more elaborate class-hierarchy design described in `agent-brief.md` in practice, and stayed simple enough to be reliable:

```python
CHECK_REGISTRY: dict[str, Callable[[str, dict], dict]] = {
    "firewall_enabled": check_firewall,
    "antivirus_running": check_antivirus,
    "auto_updates_enabled": check_auto_updates,
    "blacklisted_software": check_blacklist,
    "disk_encryption_enabled": check_disk_encryption,
    "rdp_disabled": check_rdp_disabled,
    "password_policy": check_password_policy,
    "patch_management": check_patch_management,
    "screen_lock": check_screen_lock,
}
```

Each check function takes `(mode: "assess" | "enforce", parameters: dict)` and returns `{status, detail}` with `status ∈ {PASSED, FAILED, ENFORCED, ENFORCE_FAILED}`. All 9 checks port near-verbatim from v1 — their PowerShell/registry mechanics (`Get-NetFirewallProfile`, `Get-MpComputerStatus`, the `Microsoft.Update.AutoUpdate` COM object, `Get-BitLockerVolume`, the `fDenyTSConnections` registry value, `net accounts` parsing, `Microsoft.Update.Session`, and direct `winreg` access for screen lock) are correct and proven; only the orchestration around them changes.

Fixes relative to v1's actual behavior:

- **Two-tier cadence — settled.** v1's `api_client.py` has a fixed 5-second poll with a bare try/except and no retry/backoff logic at all — a thundering-herd risk at fleet scale. v2 replaces the single fixed poll with two tiers: a lightweight heartbeat + job-check every 10 minutes (no PowerShell, negligible load, keeps offline detection and urgent-job pickup responsive), and a full compliance scan + inventory every 1 hour (the heavier work — 9 checks plus inventory — that doesn't need to run more often). Offline detection thresholds are recalibrated to the heartbeat tier: `DEGRADED` after 2 missed heartbeats (~20 min), `OFFLINE_SUSPECTED` after 6 (~1 hour). A named event trigger — new finding, software install/uninstall, or an admin-flagged urgent job — causes an immediate out-of-cycle report, bypassing both schedules. Add jittered exponential backoff on connection failure to both tiers.
- **`PENDING_REBOOT` end to end.** v1 never implemented this as a real status anywhere in the agent or server — patch executor results only ever mention "a reboot may be required" as free text inside a `message` string. v2 makes it a first-class job/device status the agent can report and the server can act on (e.g. don't schedule a conflicting job on a device pending reboot).
- **Token storage — settled.** v1 stores the device token in plaintext `agent_config.json`. v2 uses the Windows Credential Manager (via `pywin32`) exclusively — no plaintext fallback, not even for MVP.
- **A real claim step**, matching the server-side fix in section 5.

Executors (`scan`, `patch`, `verify`, dispatched by job `type`) also port forward largely as-is — the patch executor's tiered resolution (patch_map lookup → winget → choco → direct installer → Windows Update, with fallback chaining) worked and doesn't need a redesign, just wiring into the fixed job-status lifecycle above.

---

## 7. Migration strategy

- Alembic only, from the first commit — no parallel DDL scripts of any kind (v1 had five: `init_db.py`, `migrate.py`, `db_migrate.py`, `reset_db.py`, `fix_session.py`).
- One linear migration history, autogenerated from the ORM models; hand-edited only for data migrations that autogenerate can't express.
- CI runs `alembic upgrade head` against a throwaway Postgres container as a required check on every push.
- Exactly one seed/demo-data fixture script, not several overlapping ones.

---

## 8. Secrets & config strategy

- `.env.example` committed with placeholders for every required variable; real `.env` gitignored.
- `config.py` (pydantic-settings) validates all required secrets at import time: `DATABASE_URL`, `JWT_SECRET_KEY`, `PROVISIONING_SIGNING_KEY`, `ADMIN_PASSWORD` (bootstrap only, first-run). **No default fallback for any of them** — the app refuses to start rather than silently running with a known secret, closing the exact class of bug that shipped `Admin@1234!` and `change-me-in-production-*` fallbacks in v1.

---

## 9. MVP scope vs. deferred

Directly follows CLAUDE.md's phased plan (§3, "Port features, in priority order").

**MVP — core loop (Phases 1–3, minus the tail):**
- Scaffold: repo, uv lockfile, pytest + ruff + pre-commit + CI, Docker Compose Postgres, empty FastAPI app with Jinja2 wired, no feature logic.
- Security core: Argon2 + JWT auth, tenant isolation middleware, agent enroll/device-token handshake, RBAC (`SUPER_ADMIN`/`NETWORK_ADMIN`).
- Devices: enrollment, heartbeat, offline/degraded detection, software inventory with change tracking.
- Policies: CRUD, rule mapping, device/group assignment — one implementation, shared by dashboard and API.
- The 9 compliance checks + registry, ported near-verbatim.
- Jobs: `SCAN`/`PATCH`/`VERIFY`/`REMEDIATE` lifecycle, including an enforced claim step and `PENDING_REBOOT`.
- Findings: CVE matching via NVD sync, EOL tracking, severity/CVSS, SLA-clock field populated (tracking only — the reporting UI is deferred).
- Dashboard: devices, policies, findings, jobs pages on Jinja2 + HTMX.
- Audit log of admin actions.

**Deferred (Phase 3 tail / Phase 4):**
- NDPA/GDPR/SOC2 formal report generation and the dedicated SLA-tracking dashboard page.
- Device group hierarchy beyond flat parent/child.
- Redis caching + RQ background jobs (per CLAUDE.md, must degrade gracefully when it does land).
- Query optimizer / slow-query tracking / index recommendations.
- `/metrics`, `/diagnostics`, and full monitoring endpoints.
- Packaged agent installer, demo tenant, onboarding docs (Phase 4 business-ready items).

---

## 10. v1 defects → v2 fix (traceability checklist)

| v1 defect | v2 mechanism |
|---|---|
| `CORS allow_origins=["*"]` + `allow_credentials=True` | Explicit origin allowlist from env config, validated at startup |
| Hardcoded fallback admin password (`Admin@1234!`) | Startup fails if `ADMIN_PASSWORD` unset — no fallback |
| Hardcoded JWT/HMAC secret fallbacks | Startup fails if `JWT_SECRET_KEY`/`PROVISIONING_SIGNING_KEY` unset |
| Plaintext DB credentials in a project-adjacent `.env` | `.env.example` with placeholders only; real `.env` gitignored |
| Raw SQL f-string interpolation (`routes/dashboard.py`, `auth_service.py`) | ORM + bound parameters everywhere; no route touches SQL directly |
| 5 competing DB setup/migration scripts | Alembic only, one linear history |
| 3 `ui_*_fix.py` scripts patching `app.py` by string replacement | Jinja2 + `static/`, code structured so this is never necessary |
| Duplicated policy CRUD (`policy_service.py` vs `dashboard.py`) | One service function per operation, called from every route that needs it |
| `app.py` at 3,760 lines with 15+ HTML pages as f-strings | Jinja2 templates + HTMX partials, routes → services → repositories layering |
| Two committed virtualenvs | uv lockfile, `.venv` gitignored, never committed |
| 68 stray `print()` calls despite structured logging existing | Structured logging (`logging`) everywhere; CI/lint can flag stray `print()` |
| Fail-open auth scope fallback (`dashboard.py:_get_scope()`) | Missing/invalid token is always 401 |
| Unsalted SHA-256 password reset path (`group_service.py`) | Single Argon2id path for all password hashing, no alternate path |
| `redis`/`rq` used but missing from `requirements.txt` | Dependency drift caught by CI (lockfile install from clean environment) |
| Tenant isolation retrofitted via migration 002 + a dedicated script | `tenant_id` on every tenant-scoped table from the first migration |
| No data retention/pruning policy anywhere in v1 | Tiered retention policy — routine results pruned at 7 days, findings/audit logs kept long-term, see §11 |
| Fixed 5s agent poll, no offline-detection recalibration | Two-tier cadence (10-min heartbeat, 1-hour scan) with recalibrated offline thresholds, see §6 |

---

## 11. Data retention policy

Not present in v1 at all — no table was ever pruned. A real gap for a system whose purpose is producing audit-ready compliance evidence over time; a blanket short retention window would undermine that purpose, so v2 splits retention by what a row actually represents rather than applying one rule to everything.

| Data | Retention | Rationale |
|---|---|---|
| Routine check/scan results ("still compliant, nothing changed") | 7 days, then pruned | High-volume, low-value once superseded — the device's current state is what matters day to day, not every individual no-change result. |
| `device_compliance_state` (current snapshot per device/policy) | Kept indefinitely | One row per device — this is what the dashboard and policy engine actually read; it isn't history, it's current state. |
| `findings` and remediation history | Kept well beyond 7 days (exact window TBD, see open sub-item below) | This is the audit trail the product exists to produce. Pruning it at 7 days would break SLA tracking and every compliance report. |
| `audit_logs` (admin actions) | Kept well beyond 7 days, same reasoning | Accountability record; short retention undermines the audit-log feature's purpose. |

Implementation: a scheduled cleanup job (reusing v1's `/compliance/cleanup` / `/compliance/retention-policy` concept, which existed but was never wired to an actual scheduled task) prunes routine results older than 7 days. Findings and audit logs are explicitly excluded from that job — they age out only if a future, separately-approved retention policy says so.

Open sub-item: the exact retention window for findings/audit logs should be checked against actual NDPA/GDPR retention expectations rather than picked arbitrarily. Flagged for follow-up before Phase 3 (Findings) work begins — not blocking Phase 1 scaffolding.

---

## Open items for review

All open items from the original draft are now resolved:

- **Poll interval** — settled as a two-tier cadence (10-min heartbeat/job-check, 1-hour full compliance scan), see §6.
- **Device token storage** — settled as Windows Credential Manager only, no plaintext fallback, see §6.
- **Data retention** — settled as a tiered policy, see §11.

Everything else above reflects decisions already settled by CLAUDE.md or resolved during this planning pass (uv, async, HTMX). No open items remain before Phase 1 scaffolding begins.
