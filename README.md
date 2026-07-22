# AVPCM-ZT v2

Automated Vulnerability Patch Compliance Management for Zero Trust — see
[ARCHITECTURE.md](ARCHITECTURE.md) for the full design and [CLAUDE.md](CLAUDE.md)
for the rebuild brief. This repo is currently at **Phase 1 (scaffold)**: no
feature logic yet, just the base app, empty routers, migrations wiring, and
CI.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages the Python version and venv for you)
- Docker, for local Postgres

## Setup

```powershell
uv sync --dev --group agent
cp .env.example .env   # then fill in real values — the app won't start without them
docker compose -f infra/docker-compose.yml up -d postgres
uv run alembic upgrade head
```

## Run the server

```powershell
uv run uvicorn src.main:app --app-dir server --reload --port 8000
```

Visit `http://localhost:8000/health` and `http://localhost:8000/`.

## Run the agent

Not runnable yet — lands in Phase 2 alongside enrollment (`agent/agent_runner.py`
currently raises `NotImplementedError`).

## Tests / lint

```powershell
uv run pytest
uv run ruff check .
uv run mypy server/src agent
```

## New migration

```powershell
uv run alembic revision --autogenerate -m "describe the change"
uv run alembic upgrade head
```
