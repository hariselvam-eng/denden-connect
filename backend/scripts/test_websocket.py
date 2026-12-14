
import asyncio
import json
import os
import uuid
import websockets

CONVERSATION_ID = "21b73d5c-eb4e-4c19-83aa-4b5e5c288835"
TOKEN = os.environ["DEN_DEN_TEST_TOKEN"]

async def main():
    uri = f"ws://localhost:8000/api/v1/ws/conversations/{CONVERSATION_ID}"

    async with websockets.connect(uri) as ws:
        await ws.send(json.dumps({
            "type": "authenticate",
            "access_token": TOKEN
        }))

        while True:
            event = json.loads(await ws.recv())
            print("RECEIVED:", json.dumps(event, indent=2))

            if event.get("type") == "connected":
                break

        message = {
            "type": "message",
            "client_message_id": str(uuid.uuid4()),
            "content": "Real-time WebSocket test from DEN DEN CONNECT!"
        }

        await ws.send(json.dumps(message))

        while True:
            event = json.loads(await ws.recv())
            print("RECEIVED:", json.dumps(event, indent=2))

            if event.get("type") == "message_ack":
                break

asyncio.run(main())
