
import asyncio
import websockets

WS_URL = "ws://localhost:8000/api/v1/ws/conversations/21b73d5c-eb4e-4c19-83aa-4b5e5c288835"


async def attempt_connection(number):
    try:
        async with websockets.connect(
            WS_URL,
            open_timeout=5,
            close_timeout=2,
        ) as ws:
            try:
                await asyncio.wait_for(ws.recv(), timeout=3)
                return number, "MESSAGE_RECEIVED"

            except websockets.exceptions.ConnectionClosed as exc:
                return number, f"CLOSED_{exc.code}"

            except asyncio.TimeoutError:
                return number, "STILL_OPEN"

    except websockets.exceptions.ConnectionClosed as exc:
        return number, f"CLOSED_{exc.code}"

    except Exception as exc:
        return number, f"ERROR_{type(exc).__name__}: {exc}"


async def main():
    results = await asyncio.gather(
        *(attempt_connection(i) for i in range(1, 12))
    )

    for number, result in sorted(results):
        print(f"Connection {number}: {result}")

    blocked = sum(result == "CLOSED_4429" for _, result in results)

    print(f"\nConnections rejected with 4429: {blocked}")


if __name__ == "__main__":
    asyncio.run(main())
