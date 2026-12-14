
import asyncio

from sqlalchemy import text

from app.db.session import engine
from app.core.redis import redis_client


async def test_connections():
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text("SELECT 1"))
            print("PostgreSQL:", result.scalar())

        redis_result = await redis_client.ping()
        print("Redis:", redis_result)

        print("\nDEN DEN CONNECT DATABASE CONNECTIONS SUCCESSFUL!")

    finally:
        await engine.dispose()
        await redis_client.aclose()


if __name__ == "__main__":
    asyncio.run(test_connections())
