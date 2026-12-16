
import asyncio
import json
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest

from app.websockets.manager import ConnectionManager, REDIS_CHANNEL


@pytest.mark.asyncio
async def test_publish_generates_valid_event_id():
    manager = ConnectionManager()
    manager.redis = AsyncMock()
    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    conversation_id = uuid4()
    event = {"type": "message.created", "message_id": str(uuid4())}

    try:
        await manager.publish(conversation_id, event)
    finally:
        manager.listener_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await manager.listener_task

    args = manager.redis.publish.await_args.args
    assert args[0] == REDIS_CHANNEL

    payload = json.loads(args[1])
    assert UUID(payload["event_id"])
    assert payload["conversation_id"] == str(conversation_id)
    assert payload["event"] == event


@pytest.mark.asyncio
async def test_publish_preserves_supplied_event_id():
    manager = ConnectionManager()
    manager.redis = AsyncMock()
    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    supplied_id = str(uuid4())
    event = {"type": "message.created", "event_id": supplied_id}

    try:
        await manager.publish(uuid4(), event)
    finally:
        manager.listener_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await manager.listener_task

    payload = json.loads(manager.redis.publish.await_args.args[1])
    assert payload["event_id"] == supplied_id
    assert "event_id" not in payload["event"]


@pytest.mark.asyncio
async def test_publish_rejects_invalid_supplied_event_id():
    manager = ConnectionManager()
    manager.redis = AsyncMock()
    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    try:
        with pytest.raises(ValueError):
            await manager.publish(
                uuid4(),
                {"type": "message.created", "event_id": "not-a-uuid"},
            )
        manager.redis.publish.assert_not_awaited()
    finally:
        manager.listener_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await manager.listener_task


@pytest.mark.asyncio
async def test_publish_rejects_non_dictionary_event():
    manager = ConnectionManager()
    manager.redis = AsyncMock()
    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    try:
        with pytest.raises(ValueError, match="dictionary"):
            await manager.publish(uuid4(), ["invalid"])
        manager.redis.publish.assert_not_awaited()
    finally:
        manager.listener_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await manager.listener_task


def test_processed_event_cache_is_bounded(monkeypatch):
    manager = ConnectionManager()
    monkeypatch.setattr(
        "app.websockets.manager.MAX_PROCESSED_EVENTS",
        3,
    )

    for _ in range(5):
        manager._remember_event(str(uuid4()))

    assert len(manager.processed_event_ids) == 3

# VIVRE_INBOX_PUBLISH_REGRESSION_TESTS

# ---------------------------------------------------------
# Publish keeps conversation event and recipient metadata
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_publish_preserves_event_and_recipient_metadata():
    manager = ConnectionManager()

    conversation_id = uuid4()
    recipient_ids = [str(uuid4()), str(uuid4())]

    manager.redis = AsyncMock()
    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    event = {
        "type": "message.created",
        "message_id": str(uuid4()),
    }

    try:
        await manager.publish(
            conversation_id,
            event,
            recipient_user_ids=recipient_ids,
        )
    finally:
        manager.listener_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await manager.listener_task

    payload = json.loads(manager.redis.publish.await_args.args[1])

    assert payload["conversation_id"] == str(conversation_id)
    assert payload["event"] == event
    assert payload["recipient_user_ids"] == recipient_ids
    assert UUID(payload["event_id"])
