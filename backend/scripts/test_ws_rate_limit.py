
import asyncio
import uuid

from app.core.redis import redis_client
from app.middleware.websocket_rate_limit import allow_websocket_auth


async def main():
    test_ip = f"test-{uuid.uuid4()}"

    key = f"rate_limit:ws_auth:{test_ip}"

    try:
        results = []

        for attempt in range(11):
            allowed = await allow_websocket_auth(test_ip)
            results.append(allowed)
            print(f"Attempt {attempt + 1}: {'ALLOWED' if allowed else 'BLOCKED'}")

        allowed_count = sum(results)

        print("\nAllowed:", allowed_count)
        print("11th attempt:", results[-1])

        assert allowed_count == 10
        assert results[-1] is False

        print("\nRATE LIMIT TEST PASSED")

    finally:
        await redis_client.delete(key)


if __name__ == "__main__":
    asyncio.run(main())
