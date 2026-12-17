import asyncio
import importlib
import json
import logging
import math
import uuid

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.models.outbox_event import OutboxEvent

logger = logging.getLogger(__name__)

BATCH_SIZE = 50
POLL_INTERVAL = 1
LEASE_SECONDS = 60
MAX_BACKOFF_SECONDS = 300

REDIS_CHANNEL = "denden:ws:events"


# ---------------------------------------------------------
# Dependency compatibility
# ---------------------------------------------------------

def _resolve_attribute(candidates):
    """
    Resolve a dependency from common project module locations.
    """
    for module_name, attribute_name in candidates:
        try:
            module = importlib.import_module(module_name)
            value = getattr(module, attribute_name, None)

            if value is not None:
                return value

        except (ImportError, AttributeError):
            continue

    return None


AsyncSessionLocal = _resolve_attribute([
    ("app.db.session", "AsyncSessionLocal"),
    ("app.db.database", "AsyncSessionLocal"),
    ("app.database", "AsyncSessionLocal"),
    ("app.db", "AsyncSessionLocal"),
])


class RedisClientProxy:
    """
    Stable monkeypatchable proxy.

    Resolves the actual Redis client lazily.
    """

    def __init__(self):
        self._client = None

    def _resolve(self):
        if self._client is not None:
            return self._client

        self._client = _resolve_attribute([
            ("app.core.redis", "redis_client"),
            ("app.core.redis", "redis"),
            ("app.db.redis", "redis_client"),
            ("app.db.redis", "redis"),
            ("app.redis", "redis_client"),
        ])

        if self._client is None:
            raise RuntimeError(
                "Redis client not found. Configure app.workers.outbox_worker.redis_client"
            )

        return self._client

    async def publish(self, *args, **kwargs):
        return await self._resolve().publish(*args, **kwargs)


redis_client = RedisClientProxy()


def _session_factory(factory=None):
    resolved = factory or AsyncSessionLocal

    if resolved is None:
        raise RuntimeError(
            "AsyncSessionLocal is not configured. "
            "Set app.workers.outbox_worker.AsyncSessionLocal "
            "or pass session_factory explicitly."
        )

    return resolved


def utc_now():
    return datetime.now(timezone.utc)


def retry_delay(attempts: int) -> int:
    exponent = min(max(attempts, 1), 9)
    return min(int(math.pow(2, exponent)), MAX_BACKOFF_SECONDS)


# ---------------------------------------------------------
# Claim events
# ---------------------------------------------------------

async def claim_events(session_factory=None):
    """
    Atomically claim pending outbox events.

    Returns [(event_id, lease_token), ...].
    """
    factory = _session_factory(session_factory)

    now = utc_now()
    lease_expiry = now + timedelta(seconds=LEASE_SECONDS)

    claimed = []

    async with factory() as session:
        async with session.begin():
            statement = (
                select(OutboxEvent)
                .where(
                    OutboxEvent.published_at.is_(None),
                    OutboxEvent.next_attempt_at <= now,
                    (
                        OutboxEvent.lease_until.is_(None)
                        | (OutboxEvent.lease_until < now)
                    ),
                )
                .order_by(
                    OutboxEvent.created_at,
                    OutboxEvent.id,
                )
                .limit(BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )

            result = await session.execute(statement)
            events = result.scalars().all()

            for event in events:
                token = uuid.uuid4()

                event.lease_until = lease_expiry
                event.lease_token = token
                event.attempts = (event.attempts or 0) + 1

                claimed.append((event.id, token))

    return claimed


# ---------------------------------------------------------
# Publish event
# ---------------------------------------------------------

async def publish_event(
    event_id,
    lease_token,
    session_factory=None,
    redis=None,
):
    """
    Publish a claimed event and conditionally acknowledge it.

    Supports existing calls:
        await publish_event(event_id, token)

    Also supports dependency injection:
        await publish_event(event_id, token, factory, redis)
    """
    factory = _session_factory(session_factory)
    redis = redis or redis_client

    async with factory() as session:
        event = await session.get(OutboxEvent, event_id)

        if event is None:
            logger.warning("Outbox event %s missing", event_id)
            return False

        if event.published_at is not None:
            return False

        if event.lease_token != lease_token:
            logger.warning("Outbox event %s lease ownership lost", event_id)
            return False

        now = utc_now()

        if event.lease_until is None or event.lease_until <= now:
            logger.warning("Outbox event %s lease expired", event_id)
            return False

        event_payload = dict(event.payload or {})

    # Existing payload structure:
    # {
    #   "conversation_id": "...",
    #   "event": {"type": "..."}
    # }

    # Existing payload structure:
    # {
    #   "conversation_id": "...",
    #   "event": {"type": "..."},
    #   "recipient_user_ids": ["...", "..."]  # optional
    # }
    conversation_id = event_payload.get("conversation_id")
    event_data = event_payload.get("event")
    recipient_user_ids = event_payload.get("recipient_user_ids", [])
    disconnect_user_ids = event_payload.get("disconnect_user_ids", [])

    if not conversation_id:
        raise ValueError(
            f"Outbox event {event_id} missing conversation_id"
        )

    if not isinstance(event_data, dict):
        raise ValueError(
            f"Outbox event {event_id} missing valid event object"
        )

    if not isinstance(recipient_user_ids, list):
        raise ValueError(
            f"Outbox event {event_id} has invalid recipient_user_ids"
        )

    if not isinstance(disconnect_user_ids, list):
        raise ValueError(
            f"Outbox event {event_id} has invalid disconnect_user_ids"
        )

    conversation_id = str(uuid.UUID(str(conversation_id)))

    normalized_recipient_ids = [
        str(uuid.UUID(str(user_id)))
        for user_id in recipient_user_ids
    ]

    normalized_disconnect_ids = [
        str(uuid.UUID(str(user_id)))
        for user_id in disconnect_user_ids
    ]

    outgoing_event = dict(event_data)
    outgoing_event["event_id"] = str(event_id)

    envelope = {
        "event_id": str(event_id),
        "conversation_id": conversation_id,
        "event": outgoing_event,
        "recipient_user_ids": normalized_recipient_ids,
        "disconnect_user_ids": normalized_disconnect_ids,
    }

    await redis.publish(
        REDIS_CHANNEL,
        json.dumps(envelope, default=str),
    )


    # Fenced acknowledgement. Only current lease owner can ack.
    async with factory() as session:
        async with session.begin():
            statement = (
                update(OutboxEvent)
                .where(
                    OutboxEvent.id == event_id,
                    OutboxEvent.lease_token == lease_token,
                    OutboxEvent.published_at.is_(None),
                )
                .values(
                    published_at=utc_now(),
                    lease_until=None,
                    lease_token=None,
                    last_error=None,
                )
            )

            result = await session.execute(statement)

            return result.rowcount == 1


# ---------------------------------------------------------
# Record failure
# ---------------------------------------------------------

async def record_failure(
    event_id,
    lease_token,
    error,
    session_factory=None,
):
    """
    Record a retry only if the supplied lease token is current.

    Compatible with:
        await record_failure(event_id, token, error)
    """
    factory = _session_factory(session_factory)

    async with factory() as session:
        event = await session.get(OutboxEvent, event_id)

        if event is None:
            return False

        if event.published_at is not None:
            return False

        if event.lease_token != lease_token:
            logger.warning(
                "Failure update rejected for stale lease %s",
                event_id,
            )
            return False

        delay = retry_delay(event.attempts or 1)
        next_attempt = utc_now() + timedelta(seconds=delay)

    async with factory() as session:
        async with session.begin():
            statement = (
                update(OutboxEvent)
                .where(
                    OutboxEvent.id == event_id,
                    OutboxEvent.lease_token == lease_token,
                    OutboxEvent.published_at.is_(None),
                )
                .values(
                    next_attempt_at=next_attempt,
                    lease_until=None,
                    lease_token=None,
                    last_error=str(error)[:2000],
                )
            )

            result = await session.execute(statement)

            return result.rowcount == 1


# ---------------------------------------------------------
# Batch processing
# ---------------------------------------------------------


async def process_batch(
    session_factory=None,
    redis=None,
):
    """
    Process a batch of claimed outbox events.
    Continues processing even if an individual event fails.
    """
    claimed = (
        await claim_events()
        if session_factory is None
        else await claim_events(session_factory)
    )

    processed = 0

    for event_id, token in claimed:
        processed += 1

        try:
            if session_factory is None and redis is None:
                await publish_event(event_id, token)
            else:
                await publish_event(
                    event_id,
                    token,
                    session_factory,
                    redis,
                )

        except Exception as exc:
            logger.exception(
                "Outbox event %s failed",
                event_id,
            )

            try:
                if session_factory is None:
                    await record_failure(
                        event_id,
                        token,
                        exc,
                    )
                else:
                    await record_failure(
                        event_id,
                        token,
                        exc,
                        session_factory,
                    )
            except Exception:
                logger.exception(
                    "Failed recording outbox failure for %s",
                    event_id,
                )

    return processed



# ---------------------------------------------------------
# Worker lifecycle
# ---------------------------------------------------------

async def run_outbox_worker(
    stop_event,
    session_factory=None,
    redis=None,
):
    factory = _session_factory(session_factory)
    redis = redis or redis_client

    logger.info("Outbox worker started")

    while not stop_event.is_set():
        try:
            await process_batch(factory, redis)

        except asyncio.CancelledError:
            raise

        except Exception:
            logger.exception("Outbox worker batch failed")

        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=POLL_INTERVAL,
            )

        except asyncio.TimeoutError:
            pass

    logger.info("Outbox worker stopped")
