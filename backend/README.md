# DEN DEN CONNECT

A FastAPI real-time messaging backend built around PostgreSQL, Redis, WebSockets, refresh-token rotation, idempotent message writes, and a transactional outbox.

## Features

- Username/email registration and login; Argon2-backed password hashing through `pwdlib`
- Short-lived JWT access tokens and persisted, hashed, rotating refresh tokens
- User profile/search endpoints
- Direct and group conversations with membership and group-admin authorization
- REST message history and idempotent send API
- Authenticated WebSocket messaging, ACKs, reconnect history synchronization, and per-user rate limiting
- PostgreSQL transactional outbox with leased batch claims and retry/backoff
- Redis Pub/Sub fan-out across API instances
- Docker Compose development stack and GitHub Actions CI

## Requirements

- Python 3.11+
- Docker Desktop / Docker Compose
- PostgreSQL 16 and Redis 7 (Compose starts these)

## Local setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-docker.txt
Copy-Item .env.example .env
```

Set `DATABASE_URL`, `REDIS_URL`, and `JWT_SECRET_KEY` in `.env` for local execution. For Docker Compose, configure `deployment/docker/.env` using `deployment/docker/.env.example`.

Start services:

```powershell
docker compose --env-file deployment/docker/.env -f deployment/docker/docker-compose.yml up -d --build
```

Apply migrations from the API container:

```powershell
docker compose --env-file deployment/docker/.env -f deployment/docker/docker-compose.yml exec api alembic upgrade head
```

API docs: `http://localhost:8000/docs`

Health endpoints:
- `/health` — liveness
- `/health/ready` — dependency readiness (PostgreSQL + Redis)

## Tests

Create a dedicated database whose name ends with `_test`; the test fixture drops and recreates tables in that database.

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://<user>:<password>@localhost:5433/denden_connect_test"
pytest -q
```

Never point `TEST_DATABASE_URL` at a development or production database.

## Security and deployment notes

- Do not commit `.env` files or share them in project archives.
- Rotate credentials/secrets if a populated environment file has been shared.
- Use a strong, unique JWT signing secret in production (at least 32 characters).
- Terminate TLS at a trusted reverse proxy; expose PostgreSQL only to trusted networks.
- Redis must remain private and should use authenticated/TLS access in production.
- Configure trusted proxy handling explicitly before relying on forwarded client IP headers.
- `/health` is liveness; use `/health/ready` for readiness probes.

## Architecture

See [`docs/architecture.md`](docs/architecture.md) for component and message-delivery flows.
