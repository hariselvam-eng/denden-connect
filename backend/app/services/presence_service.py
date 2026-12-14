from __future__ import annotations

import time
from uuid import UUID

from redis.asyncio import Redis


class PresenceService:
    """Redis-backed, multi-instance user presence tracking."""

    KEY_PREFIX = "denden:presence"
    DEFAULT_TTL_SECONDS = 60

    def __init__(
        self,
        redis: Redis,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")

        self.redis = redis
        self.ttl_seconds = ttl_seconds

    def _key(self, user_id: UUID | str) -> str:
        return f"{self.KEY_PREFIX}:{user_id}:connections"

    async def register_connection(
        self,
        user_id: UUID | str,
        connection_id: str,
    ) -> bool:
        """
        Register/refresh a connection lease.
        Returns True when this user transitions from offline to online.
        """
        now = time.time()
        expiry = now + self.ttl_seconds
        key = self._key(user_id)

        script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])
        local expiry = tonumber(ARGV[2])
        local connection_id = ARGV[3]
        local ttl = tonumber(ARGV[4])

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
        local before = redis.call('ZCARD', key)

        redis.call('ZADD', key, expiry, connection_id)
        redis.call('EXPIRE', key, ttl * 2)

        return before
        """

        previous_count = await self.redis.eval(
            script,
            1,
            key,
            now,
            expiry,
            connection_id,
            self.ttl_seconds,
        )

        return int(previous_count) == 0

    async def heartbeat(
        self,
        user_id: UUID | str,
        connection_id: str,
    ) -> bool:
        """Renew a connection lease; False means it was no longer registered."""
        now = time.time()
        expiry = now + self.ttl_seconds
        key = self._key(user_id)

        script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])
        local expiry = tonumber(ARGV[2])
        local connection_id = ARGV[3]
        local ttl = tonumber(ARGV[4])

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)

        if redis.call('ZSCORE', key, connection_id) == false then
            return 0
        end

        redis.call('ZADD', key, expiry, connection_id)
        redis.call('EXPIRE', key, ttl * 2)
        return 1
        """

        result = await self.redis.eval(
            script,
            1,
            key,
            now,
            expiry,
            connection_id,
            self.ttl_seconds,
        )

        return bool(result)

    async def unregister_connection(
        self,
        user_id: UUID | str,
        connection_id: str,
    ) -> bool:
        """
        Remove a connection.
        Returns True when no active connections remain.
        """
        now = time.time()
        key = self._key(user_id)

        script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])
        local connection_id = ARGV[2]

        redis.call('ZREM', key, connection_id)
        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)

        local count = redis.call('ZCARD', key)
        if count == 0 then
            redis.call('DEL', key)
            return 1
        end

        return 0
        """

        result = await self.redis.eval(
            script,
            1,
            key,
            now,
            connection_id,
        )

        return bool(result)

    async def is_online(self, user_id: UUID | str) -> bool:
        now = time.time()
        key = self._key(user_id)

        script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
        return redis.call('ZCARD', key)
        """

        count = await self.redis.eval(script, 1, key, now)
        return int(count) > 0

    async def active_connection_count(
        self,
        user_id: UUID | str,
    ) -> int:
        now = time.time()
        key = self._key(user_id)

        script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
        return redis.call('ZCARD', key)
        """

        count = await self.redis.eval(script, 1, key, now)
        return int(count)
