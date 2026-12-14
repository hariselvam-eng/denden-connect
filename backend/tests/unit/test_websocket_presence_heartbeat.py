import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.v1.endpoints.websocket import (
    _presence_heartbeat,
    PRESENCE_HEARTBEAT_SECONDS,
    PRESENCE_HEARTBEAT_RETRIES,
    PRESENCE_HEARTBEAT_RETRY_DELAY_SECONDS,
)


@pytest.mark.asyncio
async def test_heartbeat_closes_when_lease_is_lost(monkeypatch):
    presence = AsyncMock()
    presence.heartbeat.return_value = False
    websocket = AsyncMock()

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    await _presence_heartbeat(
        presence, uuid4(), "connection-1", websocket
    )

    presence.heartbeat.assert_awaited_once()
    websocket.close.assert_awaited_once_with(
        code=1013,
        reason="Presence lease lost",
    )


@pytest.mark.asyncio
async def test_heartbeat_retries_transient_error_then_succeeds(
    monkeypatch,
):
    presence = AsyncMock()
    presence.heartbeat.side_effect = [
        RuntimeError("Redis unavailable"),
        True,
    ]
    websocket = AsyncMock()
    sleep_mock = AsyncMock()

    monkeypatch.setattr(asyncio, "sleep", sleep_mock)

    async def stop_after_success(_user, _connection):
        raise asyncio.CancelledError

    presence.heartbeat.side_effect = [
        RuntimeError("Redis unavailable"),
        True,
        asyncio.CancelledError(),
    ]

    with pytest.raises(asyncio.CancelledError):
        await _presence_heartbeat(
            presence, uuid4(), "connection-2", websocket
        )

    assert presence.heartbeat.await_count == 3
    websocket.close.assert_not_awaited()
    assert sleep_mock.await_args_list[0].args == (
        PRESENCE_HEARTBEAT_SECONDS,
    )
    assert sleep_mock.await_args_list[1].args == (
        PRESENCE_HEARTBEAT_RETRY_DELAY_SECONDS,
    )


@pytest.mark.asyncio
async def test_heartbeat_closes_after_retry_exhaustion(monkeypatch):
    presence = AsyncMock()
    presence.heartbeat.side_effect = RuntimeError("Redis unavailable")
    websocket = AsyncMock()

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    await _presence_heartbeat(
        presence, uuid4(), "connection-3", websocket
    )

    assert presence.heartbeat.await_count == (
        PRESENCE_HEARTBEAT_RETRIES + 1
    )
    websocket.close.assert_awaited_once_with(
        code=1013,
        reason="Presence heartbeat unavailable",
    )