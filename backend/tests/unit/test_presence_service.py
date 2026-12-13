from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services.presence_service import PresenceService


@pytest.mark.asyncio
async def test_register_connection_reports_first_connection():
    redis = AsyncMock()
    redis.eval.return_value = 0

    service = PresenceService(redis)
    user_id = uuid4()

    became_online = await service.register_connection(
        user_id,
        "device-1",
    )

    assert became_online is True
    redis.eval.assert_awaited_once()


@pytest.mark.asyncio
async def test_register_connection_reports_existing_connection():
    redis = AsyncMock()
    redis.eval.return_value = 1

    service = PresenceService(redis)

    became_online = await service.register_connection(
        uuid4(),
        "device-2",
    )

    assert became_online is False


@pytest.mark.asyncio
async def test_heartbeat_returns_true_when_connection_exists():
    redis = AsyncMock()
    redis.eval.return_value = 1

    service = PresenceService(redis)

    renewed = await service.heartbeat(
        uuid4(),
        "device-1",
    )

    assert renewed is True


@pytest.mark.asyncio
async def test_heartbeat_returns_false_when_connection_missing():
    redis = AsyncMock()
    redis.eval.return_value = 0

    service = PresenceService(redis)

    renewed = await service.heartbeat(
        uuid4(),
        "missing-device",
    )

    assert renewed is False


@pytest.mark.asyncio
async def test_unregister_returns_false_when_other_connections_remain():
    redis = AsyncMock()
    redis.eval.return_value = 0

    service = PresenceService(redis)

    final_disconnect = await service.unregister_connection(
        uuid4(),
        "device-1",
    )

    assert final_disconnect is False


@pytest.mark.asyncio
async def test_unregister_returns_true_on_final_disconnect():
    redis = AsyncMock()
    redis.eval.return_value = 1

    service = PresenceService(redis)

    final_disconnect = await service.unregister_connection(
        uuid4(),
        "device-1",
    )

    assert final_disconnect is True


@pytest.mark.asyncio
async def test_is_online():
    redis = AsyncMock()
    redis.eval.return_value = 2

    service = PresenceService(redis)

    assert await service.is_online(uuid4()) is True


@pytest.mark.asyncio
async def test_is_offline():
    redis = AsyncMock()
    redis.eval.return_value = 0

    service = PresenceService(redis)

    assert await service.is_online(uuid4()) is False


@pytest.mark.asyncio
async def test_active_connection_count():
    redis = AsyncMock()
    redis.eval.return_value = 3

    service = PresenceService(redis)

    assert await service.active_connection_count(uuid4()) == 3


def test_invalid_ttl_rejected():
    with pytest.raises(ValueError, match="ttl_seconds"):
        PresenceService(AsyncMock(), ttl_seconds=0)
