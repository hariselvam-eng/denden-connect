
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.workers import outbox_worker


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    def __init__(self, event=None, rowcount=1):
        self.event = event
        self.rowcount = rowcount

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, model, key, **kwargs):
        return self.event

    async def execute(self, statement):
        return SimpleNamespace(rowcount=self.rowcount)

    def begin(self):
        return FakeTransaction()


class FakeEvent:
    def __init__(self, event_id=None, token=None):
        self.id = event_id or uuid4()
        self.payload = {
            "conversation_id": str(uuid4()),
            "event": {"type": "message.created"},
        }
        self.published_at = None
        self.lease_until = datetime.now(timezone.utc) + timedelta(seconds=60)
        self.lease_token = token or uuid4()
        self.attempts = 3
        self.next_attempt_at = None
        self.last_error = None


class FakeSessionFactory:
    def __init__(self, event=None, rowcount=1):
        self.event = event
        self.rowcount = rowcount

    def __call__(self):
        return FakeSession(self.event, self.rowcount)

@pytest.mark.asyncio
async def test_expired_lease_cannot_publish(monkeypatch):
    token = uuid4()
    event = FakeEvent(token=token)
    event.lease_until = datetime.now(timezone.utc) - timedelta(seconds=1)

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        FakeSessionFactory(event),
    )

    async def unexpected_publish(*args, **kwargs):
        raise AssertionError("Expired lease must not publish")

    monkeypatch.setattr(
        outbox_worker.redis_client,
        "publish",
        unexpected_publish,
    )

    result = await outbox_worker.publish_event(event.id, token)

    assert result is False

@pytest.mark.asyncio
async def test_publish_event_injects_event_id_and_publishes(monkeypatch):
    token = uuid4()
    event = FakeEvent(token=token)
    published = {}

    async def fake_publish(channel, data):
        published["channel"] = channel
        published["payload"] = json.loads(data)

    monkeypatch.setattr(
        outbox_worker, "AsyncSessionLocal",
        FakeSessionFactory(event),
    )
    monkeypatch.setattr(
        outbox_worker.redis_client, "publish", fake_publish,
    )

    result = await outbox_worker.publish_event(event.id, token)

    assert result is True
    assert published["payload"]["event_id"] == str(event.id)
    assert published["payload"]["conversation_id"] == event.payload["conversation_id"]

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"event": {"type": "message.created"}},
        {
            "conversation_id": str(uuid4()),
            "event": "not-a-dict",
        },
    ],
)
async def test_invalid_payload_does_not_publish(monkeypatch, payload):
    token = uuid4()
    event = FakeEvent(token=token)
    event.payload = payload

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        FakeSessionFactory(event),
    )

    async def unexpected_publish(*args, **kwargs):
        raise AssertionError("Invalid payload must not publish")

    monkeypatch.setattr(
        outbox_worker.redis_client,
        "publish",
        unexpected_publish,
    )

    with pytest.raises(ValueError):
        await outbox_worker.publish_event(event.id, token)

@pytest.mark.asyncio
async def test_stale_token_cannot_publish(monkeypatch):
    event = FakeEvent()
    wrong_token = uuid4()

    monkeypatch.setattr(
        outbox_worker, "AsyncSessionLocal",
        FakeSessionFactory(event),
    )

    async def unexpected_publish(*args, **kwargs):
        raise AssertionError("Stale owner must not publish")

    monkeypatch.setattr(
        outbox_worker.redis_client, "publish", unexpected_publish,
    )

    result = await outbox_worker.publish_event(event.id, wrong_token)

    assert result is False


@pytest.mark.asyncio
async def test_ack_lost_ownership_returns_false(monkeypatch):
    token = uuid4()
    event = FakeEvent(token=token)

    # Conditional UPDATE affects zero rows: token was replaced.
    monkeypatch.setattr(
        outbox_worker, "AsyncSessionLocal",
        FakeSessionFactory(event, rowcount=0),
    )

    async def fake_publish(*args, **kwargs):
        return None

    monkeypatch.setattr(
        outbox_worker.redis_client, "publish", fake_publish,
    )

    result = await outbox_worker.publish_event(event.id, token)

    assert result is False


@pytest.mark.asyncio
async def test_record_failure_only_updates_current_owner(monkeypatch):
    token = uuid4()
    event = FakeEvent(token=token)

    monkeypatch.setattr(
        outbox_worker, "AsyncSessionLocal",
        FakeSessionFactory(event),
    )

    result = await outbox_worker.record_failure(
        event.id, token, RuntimeError("Redis unavailable")
    )

    assert result is True


@pytest.mark.asyncio
async def test_record_failure_rejects_stale_token(monkeypatch):
    event = FakeEvent()
    wrong_token = uuid4()

    monkeypatch.setattr(
        outbox_worker, "AsyncSessionLocal",
        FakeSessionFactory(event),
    )

    result = await outbox_worker.record_failure(
        event.id, wrong_token, RuntimeError("stale")
    )

    assert result is False


@pytest.mark.asyncio
async def test_publish_event_missing_event_does_nothing(monkeypatch):
    monkeypatch.setattr(
        outbox_worker, "AsyncSessionLocal",
        FakeSessionFactory(None),
    )

    async def unexpected_publish(*args, **kwargs):
        raise AssertionError("Redis should not be called")

    monkeypatch.setattr(
        outbox_worker.redis_client, "publish", unexpected_publish,
    )

    result = await outbox_worker.publish_event(uuid4(), uuid4())

    assert result is False


@pytest.mark.asyncio
async def test_process_batch_continues_after_failure(monkeypatch):
    first_id, second_id = uuid4(), uuid4()
    first_token, second_token = uuid4(), uuid4()

    recorded_failures = []
    published_ids = []

    async def fake_claim_events():
        return [(first_id, first_token), (second_id, second_token)]

    async def fake_publish_event(event_id, token):
        if event_id == first_id:
            raise RuntimeError("Redis unavailable")
        published_ids.append((event_id, token))
        return True

    async def fake_record_failure(event_id, token, error):
        recorded_failures.append((event_id, token, str(error)))
        return True

    monkeypatch.setattr(outbox_worker, "claim_events", fake_claim_events)
    monkeypatch.setattr(outbox_worker, "publish_event", fake_publish_event)
    monkeypatch.setattr(outbox_worker, "record_failure", fake_record_failure)

    processed = await outbox_worker.process_batch()

    assert processed == 2
    assert recorded_failures == [
        (first_id, first_token, "Redis unavailable")
    ]
    assert published_ids == [(second_id, second_token)]
@pytest.mark.parametrize(
    "attempts, expected",
    [
        (0, 2),
        (1, 2),
        (2, 4),
        (3, 8),
        (5, 32),
        (8, 256),
        (9, 300),
        (10, 300),
        (100, 300),
    ],
)
def test_retry_delay_exponential_backoff_and_cap(attempts, expected):
    assert outbox_worker.retry_delay(attempts) == expected
# VIVRE_OUTBOX_RECIPIENT_TESTS

# ---------------------------------------------------------
# Outbox preserves recipient user IDs when publishing
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_publish_event_preserves_recipient_user_ids(monkeypatch):
    token = uuid4()
    event = FakeEvent(token=token)

    recipient_ids = [str(uuid4()), str(uuid4())]

    event.payload["recipient_user_ids"] = recipient_ids

    published = {}

    async def fake_publish(channel, data):
        published["channel"] = channel
        published["payload"] = json.loads(data)

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        FakeSessionFactory(event),
    )

    monkeypatch.setattr(
        outbox_worker.redis_client,
        "publish",
        fake_publish,
    )

    result = await outbox_worker.publish_event(event.id, token)

    assert result is True
    assert published["payload"]["recipient_user_ids"] == recipient_ids
    assert published["payload"]["conversation_id"] == event.payload["conversation_id"]
    assert published["payload"]["event"]["type"] == event.payload["event"]["type"]
    assert published["payload"]["event"]["event_id"] == str(event.id)


# VIVRE_OUTBOX_REVOCATION_TESTS

# ---------------------------------------------------------
# Outbox preserves disconnect_user_ids when publishing.
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_publish_event_preserves_disconnect_user_ids(monkeypatch):
    token = uuid4()
    event = FakeEvent(token=token)

    recipient_ids = [str(uuid4()), str(uuid4())]
    disconnect_ids = [str(uuid4())]

    event.payload["recipient_user_ids"] = recipient_ids
    event.payload["disconnect_user_ids"] = disconnect_ids

    published = {}

    async def fake_publish(channel, data):
        published["channel"] = channel
        published["payload"] = json.loads(data)

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        FakeSessionFactory(event),
    )
    monkeypatch.setattr(
        outbox_worker.redis_client,
        "publish",
        fake_publish,
    )

    result = await outbox_worker.publish_event(event.id, token)

    assert result is True
    assert published["payload"]["recipient_user_ids"] == recipient_ids
    assert published["payload"]["disconnect_user_ids"] == disconnect_ids
    assert published["payload"]["conversation_id"] == event.payload["conversation_id"]
    assert published["payload"]["event"]["type"] == event.payload["event"]["type"]
    assert published["payload"]["event"]["event_id"] == str(event.id)
