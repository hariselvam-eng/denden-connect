import asyncio
import websockets

URL = "ws://localhost:8000/api/v1/ws/conversations/21b73d5c-eb4e-4c19-83aa-4b5e5c288835"

async def attempt(i):
    try:
        async with websockets.connect(URL, open_timeout=5, close_timeout=1) as ws:
            try:
                await asyncio.wait_for(ws.recv(), timeout=2)
                return f"{i}: MESSAGE"
            except websockets.exceptions.ConnectionClosed as e:
                return f"{i}: CLOSED_{e.code}"
            except asyncio.TimeoutError:
                return f"{i}: OPEN_AFTER_2S"
    except Exception as e:
        return f"{i}: ERROR_{type(e).__name__}: {e}"

async def main():
    results = await asyncio.gather(*(attempt(i) for i in range(1, 12)))
    print("\n".join(results))
    print("4429 rejected:", sum("CLOSED_4429" in r for r in results))

asyncio.run(main())
