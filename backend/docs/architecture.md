# Architecture

## Request path

FastAPI routes use dependency-injected async SQLAlchemy sessions. Authenticated endpoints validate a signed access JWT, load the account, and check account activity. Conversation services enforce membership/admin policy; repositories perform database access.

## Message write and delivery

1. REST or WebSocket input is validated and rate-limited.
2. The sender must currently be a conversation participant.
3. PostgreSQL inserts the message under a unique `(conversation_id, sender_id, client_message_id)` key.
4. A matching `message.created` outbox row is inserted in the same transaction.
5. The client receives a durable-persistence ACK.
6. The outbox worker leases pending rows using `FOR UPDATE SKIP LOCKED`, publishes a stable event ID to Redis Pub/Sub, then marks the row published.
7. Each API process relays events to its local sockets and deduplicates recent event IDs. Clients should also deduplicate by `event_id` and message ID.

The delivery contract is **at-least-once publication**, not exactly-once socket delivery. Redis Pub/Sub does not persist subscriber delivery. PostgreSQL message history is the recovery source; clients reconnect with their last received message ID and sync missed messages.

## Operational boundaries

- PostgreSQL is the source of truth for users, conversations, messages, refresh-token state, and outbox.
- Redis supplies shared rate-limit counters and cross-instance live fan-out.
- `/health` is liveness; `/health/ready` verifies PostgreSQL and Redis.
- A Redis outage disables safe rate-limit enforcement; API routes return `503` rather than bypassing the limiter.
- The outbox worker currently runs inside each API process. Leases and `SKIP LOCKED` allow multiple workers, but deployment should monitor worker/listener health and pending outbox age.

## Important follow-up before production

- Add supervised Redis Pub/Sub listener reconnection and expose worker/listener health.
- Move the outbox worker into a dedicated worker service for independent scaling and lifecycle.
- Add retention/cleanup for expired and revoked refresh-token records and published outbox rows.
- Add structured metrics, alerting, and request/body-size limits at the proxy.
- Define account verification, password reset, message edit/delete, and moderation requirements if they are in product scope.
