
import asyncio
import asyncpg


async def main():
    connection = None

    try:
        connection = await asyncpg.connect(
            user="denden_user",
            password="denden_dev_password",
            database="denden_connect",
            host="127.0.0.1",
            port=5433  # Docker PostgreSQL host port
        )

        result = await connection.fetchval("SELECT 1")
        print("DIRECT ASYNCPG CONNECTION:", result)

    except Exception as error:
        print("CONNECTION FAILED:", repr(error))

    finally:
        if connection:
            await connection.close()


if __name__ == "__main__":
    asyncio.run(main())
