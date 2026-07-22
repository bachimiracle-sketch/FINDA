# AVPCM-ZT v2 — Rebuild Brief

This is a from-scratch rebuild of an existing working project called AVPCM-ZT (Automated Vulnerability Patch Compliance Management for Zero Trust). Read this whole file before writing any code. Do not start scaffolding until you've read the reference material below and the human has approved a plan.

## Reference implementation (read this first, it's real working code)

The original version lives locally at:

```
C:\Users\CYBERBACH\Documents\avpcm-zt
```

That folder is not this project — do not edit it, do not copy it wholesale. Read from it as ground truth when you need exact details (schemas, route signatures, check interfaces). The most useful files there, in priority order:

- `claude-ready.md` — an exhaustive brief written for an LLM to reconstruct the system: routes, data models, agent design, security notes, run instructions.
- `docs/architecture.md` — system overview with mermaid diagrams of the high-level architecture and device lifecycle.
- `docs/threat-model.md` — identified threats and mitigations (fake enrollment, token theft, replay attacks, DoS).
- `agent-brief.md` — deep detail on the endpoint agent specifically: runner loop, check registry pattern, executors, job lifecycle.
- `repo-inventory.md` — file-by-file purpose of every file in the old repo.
- `api-catalog.md` / `api-catalog-expanded.md` — human-friendly API documentation.
- `server-api/src/app.py` — the actual FastAPI app (3,760 lines — see "what to avoid" below for why that's a problem, not a template).
- `server-api/src/routes/*.py`, `server-api/src/services/*.py` — real route and service implementations.
- `agent/agent_runner.py`, `agent/compliance/checks/*.py`, `agent/executors/*.py` — real agent implementation.
- `requirements.txt` — exact dependency versions the old system used.

## Product goal

Give a security/IT team a way to continuously discover vulnerabilities on a fleet of Windows endpoints, keep them patched, and prove compliance to auditors — without requiring inbound network access to those devices. The agent always initiates contact with the server (poll-based), so it works behind NAT and corporate firewalls. This is the "Zero Trust" part of the name.

The NDPA (Nigeria Data Protection Act) reporting feature and default "NG" region in the old code suggest this is built with Nigerian regulatory compliance specifically in mind, alongside more generic frameworks (GDPR, SOC 2) that also appear in the compliance routes.

## Core feature set (from the working v1 system)

**Device & agent lifecycle**
- Secure enrollment via single-use enrollment key / provisioning code, issuing a device_id + device token
- Heartbeat reporting, with server-side offline/degraded detection
- Software inventory collection, watched for changes over time

**Vulnerability & compliance**
- CVE detection by syncing NVD data and matching it against installed software versions
- End-of-life (EOL) software tracking, separate from CVE matching
- 9 built-in compliance checks: disk_encryption_enabled, firewall_enabled, rdp_disabled, auto_updates_enabled, patch_management, antivirus_running, blacklisted_software, password_policy, screen_lock
- Policy engine: admins create policies, each policy maps to one or more check types, policies assign to individual devices or whole device groups

**Remediation**
- Job lifecycle: server creates job -> agent polls -> claims -> runs -> reports status (CLAIMED -> RUNNING -> SUCCESS/FAILED), with PENDING_REBOOT handling
- Job types: SCAN, PATCH, VERIFY, REMEDIATE
- Findings carry severity, CVSS, recommended fix, and get an SLA clock

**Organization & access**
- Multi-tenant with per-tenant quotas (device count, user count)
- Device groups in a hierarchy (parent/subgroups), with group-scoped policy and reporting
- Two roles: SUPER_ADMIN (sees everything, can impersonate a group's view) and NETWORK_ADMIN (scoped to their own group)
- Audit log of every administrative action

**Admin dashboard**
Pages: overview/stats, devices, policies, findings, jobs, SLA tracking, NDPA compliance reports, groups, users, audit log.

**Operational layer** (lower priority, build last)
- Redis caching and RQ background job queue (must degrade gracefully if Redis isn't available — this was already true in v1, keep it)
- Query optimizer / slow query tracking / index recommendations
- Prometheus-style `/metrics` endpoint, `/health`, `/health/ready`, `/diagnostics`

## What went wrong in v1 — do not repeat these

An audit of the working v1 codebase found the following. Each one is a rule for this rebuild, not just a bug report.

**Security**
- CORS was set to `allow_origins=["*"]` with `allow_credentials=True` at the same time. Never do this. Explicit origin allowlist from day one, driven by env config.
- A hardcoded fallback admin password (`Admin@1234!`) shipped in `auth_service.py` if an env var was unset. Never ship a default credential — fail startup instead if required secrets are missing.
- Real database credentials were sitting in a plaintext `.env` file inside the project folder. Secrets must never be typed directly into a committed-adjacent file; use `.env.example` with placeholders and real values only in an untracked local `.env` or a secrets manager.
- SQL was built with Python f-string interpolation in at least 3 places (`routes/dashboard.py`), splicing a tenant/group id directly into a query string. Every query must use bound parameters, no exceptions, even for values that "shouldn't" be attacker-controlled.

**Structure / duplication**
- 5 different scripts (`init_db.py`, `migrate.py`, `db_migrate.py`, `reset_db.py`, `fix_session.py`) independently reimplemented database setup/migration, several re-adding the same columns Alembic's own migrations already added. There must be exactly one migration path: Alembic. No parallel DDL scripts.
- 3 scripts (`responsive_fix.py`, `ui_patch.py`, `ui_quality_fix.py`) were committed permanently to the repo and worked by opening `app.py`, string-replacing chunks of it, and saving. This happened because the source was too unwieldy to edit directly. Structure the code so this pattern is never necessary — no one should ever need to sed their way through a source file.
- Policy CRUD logic was implemented twice: once properly through a service layer in `routes/policies.py`, and again with raw inline SQL in `routes/dashboard.py`. One feature, one implementation, one place it lives.

**Bloat / hygiene**
- `server-api/src/app.py` is 3,760 lines, with full HTML/CSS/JS pages embedded as Python f-strings for 15+ routes. Use a real template engine (Jinja2) and static files. Backend and frontend should be visually and structurally separable.
- Two full virtualenvs (`.venv/`, `server-api/venv/`) sat inside the project folders. Never commit or generate a virtualenv inside the repo tree; use `.gitignore` correctly and a lockfile-based dependency manager.
- 68 `print()` calls were found across 13 files where structured logging already existed and should have been used instead.

## Target architecture decisions for v2 (Phase 0)

- **Layering**: routes -> services -> repositories -> models. Routes only handle HTTP concerns and call services. Services hold business logic. Repositories are the only layer that touches SQL/ORM. No route should contain raw SQL.
- **Templating**: Jinja2 templates + a `static/` directory for CSS/JS. No HTML as Python strings.
- **Migrations**: Alembic only. No standalone DB scripts outside of it.
- **Dependency management**: a lockfile-based tool (uv or Poetry), no committed virtualenvs.
- **Secrets**: environment variables only, loaded via `.env` locally (gitignored) with a committed `.env.example`. Startup should fail loudly if a required secret is missing rather than falling back to a default.
- **Testing**: pytest from the start, with CI (GitHub Actions) running lint + tests on every push.
- **Tenant isolation & RBAC**: defined once as middleware/dependency, not re-implemented per route.

## Phased plan

0. **Blueprint** (this document + a follow-up ARCHITECTURE.md you should produce and get approved before writing code) — folder structure, tech choices, migration strategy, secrets strategy, RBAC/tenant model, MVP scope vs deferred features.
1. **Scaffold** — clean repo, dependency lockfile, pytest + linting + pre-commit + CI, Docker Compose for local Postgres, base FastAPI app with empty routers, Jinja2 wired up. No feature logic yet.
2. **Security-critical core** — auth, JWT, password hashing (Argon2, which v1 already did correctly — keep that part), tenant isolation middleware, agent enrollment/device-token handshake, parameterized queries enforced from the start.
3. **Port features, in priority order** — devices/policies/findings/jobs (core loop) -> agent checks/executors -> dashboard UI on templates -> NDPA/SLA reporting -> Redis/RQ performance layer last, since it's optional.
4. **Business/market ready** — packaged agent installer, Docker deployment story, monitoring/alerting on the metrics already planned, onboarding docs and a demo tenant.

## How to work

- Don't write feature code before Phase 0 and Phase 1 are done and reviewed.
- Before implementing any feature, check the reference implementation at the path above for the real behavior — don't guess at a schema or route contract when the working code already defines it.
- Every new script or file should have exactly one clear owner of its responsibility. If you're about to write a second script that does roughly what an existing one does, stop and refactor the first one instead.
- Ask before making an architecture-level decision that isn't already settled above (e.g. picking a queue library, changing the DB engine, adding a new top-level dependency).
