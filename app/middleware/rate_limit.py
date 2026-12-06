
import logging

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.redis import redis_client

logger = logging.getLogger("app.rate_limit")

RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return current
"""


class RateLimitMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next):

        # Test-only bypass; never import app.main here.
        if getattr(request.app.state, "testing", False):
            return await call_next(request)

        path = request.url.path
        method = request.method.upper()

        # Ignore non-API endpoints.
        if not path.startswith("/api/"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"

        # Stricter limits for authentication endpoints.
        if path.startswith("/api/v1/auth/"):
            limit = 10
            window = 60
            bucket = "auth"

        elif method in {"POST", "PUT", "PATCH", "DELETE"}:
            limit = 60
            window = 60
            bucket = "write"

        else:
            limit = 120
            window = 60
            bucket = "read"

        key = f"rate_limit:{bucket}:{client_ip}"

        try:
            count = await redis_client.eval(
                RATE_LIMIT_SCRIPT,
                1,
                key,
                window,
            )

        except Exception:
            logger.exception("Redis rate limiter unavailable")

            # Fail closed: do not silently disable abuse protection when
            # the shared limiter is unavailable. A 503 distinguishes this
            # infrastructure failure from a client rate-limit rejection.
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "Request protection is temporarily unavailable. Please retry."
                },
                headers={"Retry-After": "5"},
            )

        if int(count) > limit:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Rate limit exceeded. Please try again later."
                },
                headers={
                    "Retry-After": str(window),
                },
            )

        return await call_next(request)
