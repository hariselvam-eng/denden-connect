
import logging

from app.core.redis import redis_client

logger = logging.getLogger("app.websocket_rate_limit")

RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return current
"""


async def allow_websocket_auth(
    client_ip: str,
    limit: int = 10,
    window: int = 60,
) -> bool:
    key = f"rate_limit:ws_auth:{client_ip}"

    try:
        count = await redis_client.eval(
            RATE_LIMIT_SCRIPT,
            1,
            key,
            window,
        )

        allowed = int(count) <= limit

        logger.info(
            "WebSocket auth rate limit ip=%s count=%s limit=%s allowed=%s",
            client_ip,
            count,
            limit,
            allowed,
        )

        return allowed

    except Exception:
        logger.exception("Redis WebSocket rate limiter unavailable")
        return False

MESSAGE_RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return current
"""


async def allow_websocket_message(
    user_id: str,
    limit: int = 30,
    window: int = 60,
) -> bool:
    key = f"rate_limit:ws_messages:{user_id}"

    try:
        count = await redis_client.eval(
            MESSAGE_RATE_LIMIT_SCRIPT,
            1,
            key,
            window,
        )

        allowed = int(count) <= limit

        logger.info(
            "WebSocket message rate limit "
            "user=%s count=%s limit=%s allowed=%s",
            user_id,
            count,
            limit,
            allowed,
        )

        return allowed

    except Exception:
        logger.exception(
            "Redis WebSocket message limiter unavailable"
        )
        return False
