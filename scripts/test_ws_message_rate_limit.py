
import asyncio
import json
import uuid
import os

import websockets

WS_URL = "ws://localhost:8000/api/v1/ws/conversations/4af12a0e-1422-45e3-a87c-4afc2cd26ca8"



ACCESS_TOKEN = os.getenv("DEN_WS_TOKEN", "")

async def main():
    if ACCESS_TOKEN == "PASTE_YOUR_ACCESS_TOKEN_HERE":
        print("Set ACCESS_TOKEN in this script first.")
        return

    async with websockets.connect(WS_URL) as ws:
        await ws.send(json.dumps({
            "type": "authenticate",
            "access_token": ACCESS_TOKEN,
        }))

        authenticated = False

        while not authenticated:
            event = json.loads(await ws.recv())

            if event.get("type") == "connected":
                authenticated = True
                print("Authenticated successfully.")
            elif event.get("type") == "error":
                print("Authentication error:", event)
                return

        ack_count = 0
        limited_count = 0
        other_errors = 0

        for i in range(1, 32):
            await ws.send(json.dumps({
                "type": "message",
                "client_message_id": str(uuid.uuid4()),
                "content": f"Rate limiter integration test {i}",
            }))

            while True:
                response = json.loads(await ws.recv())

                if response.get("type") == "message.ack":
                    ack_count += 1
                    print(f"{i}: ACK")
                    break

                if response.get("type") == "error":
                    if response.get("code") == "message_rate_limited":
                        limited_count += 1
                        print(f"{i}: RATE LIMITED")
                    else:
                        other_errors += 1
                        print(f"{i}: OTHER ERROR {response}")
                    break

        print("\n--- RESULTS ---")
        print("ACKs:", ack_count)
        print("Rate limited:", limited_count)
        print("Other errors:", other_errors)

asyncio.run(main())
