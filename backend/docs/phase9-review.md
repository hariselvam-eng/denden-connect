# Phase 9 — Integration & Hardening Review

Reviewed the submitted application source, endpoint/service/repository layers, models/schemas, migrations, Docker configuration, tests, and operational scripts.

## Applied in this review bundle

1. **Rate-limit outage behavior:** HTTP API requests no longer fail open when Redis is unavailable. Middleware returns HTTP 503 with a short `Retry-After`; rate-limit rejections remain 429.
2. **Whitespace-only group names:** Create/update schemas trim titles and reject empty-after-trim input.
3. **Literal username search:** `%`, `_`, and backslash in user search terms are escaped so they are not treated as SQL `LIKE` wildcards.
4. **Test isolation:** The shared FastAPI app's test-only limiter bypass is enabled during the fixture and restored afterward, rather than being set only at teardown.
5. **Container health:** Docker health probes dependency readiness (`/health/ready`) instead of the liveness-only endpoint.
6. **Database exposure:** PostgreSQL host port is bound to `127.0.0.1:5433`, not every network interface.
7. **CI:** Added GitHub Actions with PostgreSQL 16 + Redis 7, Python syntax compilation, migration smoke test, and pytest.
8. **Documentation:** Added a root README, architecture/delivery contract, and a Docker environment example.

## Important architecture contract

Message writes and their outbox rows are committed together. Outbox publication is retryable/at-least-once; Redis Pub/Sub itself is not durable for disconnected subscribers. PostgreSQL history is the recovery source, and clients should deduplicate by stable event/message IDs.

## Remaining production-hardening work

- Add supervised reconnection and health visibility for the Redis Pub/Sub listener; currently an unexpected listener exception can terminate its task.
- Run the outbox worker as a separately managed service, with metrics for pending count, oldest age, and retry attempts.
- Implement retention/cleanup for old published outbox rows and expired/revoked refresh-token rows.
- Add explicit proxy trust configuration, body-size limits, metrics/alerts, and TLS deployment configuration.
- Product scope still needs decisions for email verification, password reset, message edit/delete, and moderation.

## Validation in this review environment

- Python compileall and AST parsing passed for 75 Python files.
- Full pytest could not be executed here because this sandbox does not have `asyncpg` installed and network access is unavailable for installing it. The project owner reported the existing baseline suite as 36/36 passing before these changes. The added Phase 9 unit tests and CI workflow are included for verification in the project's environment.
