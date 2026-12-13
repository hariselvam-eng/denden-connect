
import asyncio
import json
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
from fastapi import WebSocketDisconnect

from app.websockets.manager import ConnectionManager, REDIS_CHANNEL


# ---------------------------------------------------------
# 1. Connect and disconnect lifecycle
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_connect_and_disconnect():
    manager = ConnectionManager()
    conversation_id = uuid4()
    websocket = AsyncMock()

    await manager.connect(conversation_id, websocket)

    assert websocket in manager.active_connections[conversation_id]

    await manager.disconnect(conversation_id, websocket)

    assert conversation_id not in manager.active_connections


# ---------------------------------------------------------
# 2. Broadcast sends event to connected sockets
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_broadcast_sends_event_to_connections():
    manager = ConnectionManager()
    conversation_id = uuid4()
    websocket = AsyncMock()
    event = {"type": "message.created"}

    await manager.connect(conversation_id, websocket)
    await manager.broadcast_local(conversation_id, event)

    websocket.send_json.assert_awaited_once_with(event)


# ---------------------------------------------------------
# 3. Dead WebSocket is removed after broadcast failure
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_broadcast_removes_dead_connection():
    manager = ConnectionManager()
    conversation_id = uuid4()
    websocket = AsyncMock()

    websocket.send_json.side_effect = WebSocketDisconnect()

    await manager.connect(conversation_id, websocket)
    await manager.broadcast_local(
        conversation_id,
        {"type": "test"},
    )

    assert conversation_id not in manager.active_connections


# ---------------------------------------------------------
# 4. Redis listener deduplicates repeated event IDs
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_listener_deduplicates_events():
    manager = ConnectionManager()
    conversation_id = uuid4()
    event_id = str(uuid4())
    websocket = AsyncMock()

    await manager.connect(conversation_id, websocket)

    payload = {
        "event_id": event_id,
        "conversation_id": str(conversation_id),
        "event": {"type": "message.created"},
    }

    class FakePubSub:
        async def listen(self):
            for _ in range(2):
                yield {
                    "type": "message",
                    "data": json.dumps(payload),
                }

    manager.pubsub = FakePubSub()

    await manager._listen_for_events()

    websocket.send_json.assert_awaited_once_with(
        {
            "type": "message.created",
            "event_id": event_id,
        }
    )

    assert event_id in manager.processed_event_ids


# ---------------------------------------------------------
# 5. Invalid Redis messages are ignored
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_listener_ignores_invalid_messages():
    manager = ConnectionManager()
    conversation_id = uuid4()
    websocket = AsyncMock()

    await manager.connect(conversation_id, websocket)

    valid_payload = {
        "event_id": str(uuid4()),
        "conversation_id": str(conversation_id),
        "event": {"type": "valid.event"},
    }

    class FakePubSub:
        async def listen(self):
            yield {
                "type": "message",
                "data": "not-json",
            }
            yield {
                "type": "message",
                "data": json.dumps({"invalid": "payload"}),
            }
            yield {
                "type": "message",
                "data": json.dumps(valid_payload),
            }

    manager.pubsub = FakePubSub()

    await manager._listen_for_events()

    websocket.send_json.assert_awaited_once_with(
        {
            "type": "valid.event",
            "event_id": valid_payload["event_id"],
        }
    )


# ---------------------------------------------------------
# 6. Redis publish sends payload to expected channel
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_publish_sends_event_to_redis():
    manager = ConnectionManager()
    conversation_id = uuid4()

    fake_redis = AsyncMock()
    manager.redis = fake_redis
    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    event = {"type": "message.created"}

    try:
        await manager.publish(conversation_id, event)
    finally:
        manager.listener_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await manager.listener_task

    fake_redis.publish.assert_awaited_once()

    args = fake_redis.publish.await_args.args
    assert args[0] == REDIS_CHANNEL

    published_payload = json.loads(args[1])
    assert "event_id" in published_payload
    assert published_payload["conversation_id"] == str(conversation_id)
    assert published_payload["event"] == event


# ---------------------------------------------------------
# 7. Publish without Redis initialization raises RuntimeError
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_publish_without_redis_raises():
    manager = ConnectionManager()

    with pytest.raises(RuntimeError, match="not initialized"):
        await manager.publish(uuid4(), {"type": "test"})


# ---------------------------------------------------------
# ---------------------------------------------------------
# 8. Stop clears connections and closes PubSub
# ---------------------------------------------------------
@pytest.mark.asyncio
async def test_stop_cleans_up_resources():
    manager = ConnectionManager()
    conversation_id = uuid4()
    websocket = AsyncMock()

    await manager.connect(conversation_id, websocket)

    fake_pubsub = AsyncMock()
    manager.pubsub = fake_pubsub

    manager.listener_task = asyncio.create_task(asyncio.sleep(60))

    await manager.stop()

    assert manager.listener_task is None
    assert manager.pubsub is None
    assert manager.redis is None
    assert manager.active_connections == {}

    fake_pubsub.unsubscribe.assert_awaited_once_with(REDIS_CHANNEL)
    fake_pubsub.aclose.assert_awaited_once()
@pytest.mark.asyncio
async def test_connect_without_accept_registers_socket():
    manager = ConnectionManager()
    conversation_id = uuid4()
    websocket = AsyncMock()

    await manager.connect(
        conversation_id,
        websocket,
        accept=False,
    )

    websocket.accept.assert_not_awaited()
    assert websocket in manager.active_connections[conversation_id]