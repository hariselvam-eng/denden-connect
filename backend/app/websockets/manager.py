
import asyncio
import json
import logging
from collections import OrderedDict
from contextlib import suppress
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)

REDIS_CHANNEL = "denden:ws:events"
MAX_PROCESSED_EVENTS = 10_000
MAX_PROCESSED_EVENT_IDS = MAX_PROCESSED_EVENTS
LISTENER_RETRY_SECONDS = 3


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[object, set[WebSocket]] = {}
        self.conversation_connection_users: dict[object, dict[WebSocket, object]] = {}
        self.active_user_connections: dict[object, set[WebSocket]] = {}

        self.lock = asyncio.Lock()
        self.redis = None
        self.pubsub = None
        self.listener_task: asyncio.Task | None = None
        self.listener_stop_event: asyncio.Event | None = None
        self.processed_event_ids: OrderedDict[str, None] = OrderedDict()

    @staticmethod
    def _normalized_key(value):
        try:
            return UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            return value

    @staticmethod
    def _resolve_key(value, connections):
        if value in connections:
            return value

        parsed = ConnectionManager._normalized_key(value)
        if parsed in connections:
            return parsed

        parsed_string = str(parsed)
        if parsed_string in connections:
            return parsed_string

        return value

    async def start(self, redis_client):
        """Start one Redis Pub/Sub listener supervisor."""
        if self.listener_task is not None and not self.listener_task.done():
            return

        self.redis = redis_client
        self.listener_stop_event = asyncio.Event()
        self.listener_task = asyncio.create_task(
            self._listener_supervisor(),
            name="websocket-redis-listener",
        )
        logger.info("WebSocket listener supervisor started")

    async def stop(self):
        """Stop listener and close all active WebSocket connections."""
        if self.listener_stop_event:
            self.listener_stop_event.set()

        task = self.listener_task
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        self.listener_task = None

        if self.pubsub:
            with suppress(Exception):
                await self.pubsub.unsubscribe(REDIS_CHANNEL)
            with suppress(Exception):
                await self.pubsub.aclose()
            self.pubsub = None

        await self.disconnect_all()
        self.redis = None
        logger.info("WebSocket manager stopped")

    async def _listener_supervisor(self):
        """Restart the Redis listener after unexpected disconnects."""
        stop_event = self.listener_stop_event

        while stop_event and not stop_event.is_set():
            current_pubsub = None

            try:
                if self.redis is None:
                    raise RuntimeError("Redis client is not configured")

                current_pubsub = self.redis.pubsub()
                self.pubsub = current_pubsub

                await current_pubsub.subscribe(REDIS_CHANNEL)
                logger.info("Subscribed to Redis channel %s", REDIS_CHANNEL)

                await self._listen_for_events(current_pubsub)

                if not stop_event.is_set():
                    logger.warning("Redis listener ended unexpectedly")

            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Redis listener failed; reconnecting")
            finally:
                if current_pubsub:
                    with suppress(Exception):
                        await current_pubsub.unsubscribe(REDIS_CHANNEL)
                    with suppress(Exception):
                        await current_pubsub.aclose()

                if self.pubsub is current_pubsub:
                    self.pubsub = None

            if stop_event.is_set():
                break

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=LISTENER_RETRY_SECONDS,
                )
            except asyncio.TimeoutError:
                pass

        logger.info("Redis listener supervisor exited")

    async def connect(
        self,
        conversation_id,
        websocket: WebSocket,
        *,
        user_id=None,
        accept: bool = True,
    ):
        """Register a conversation socket and its authenticated user."""
        if accept:
            await websocket.accept()

        key = self._normalized_key(conversation_id)

        async with self.lock:
            self.active_connections.setdefault(key, set()).add(websocket)
            self.conversation_connection_users.setdefault(key, {})[websocket] = (
                self._normalized_key(user_id) if user_id is not None else None
            )

        logger.debug("Client connected to conversation %s", conversation_id)

    async def disconnect(self, conversation_id, websocket: WebSocket):
        """Remove a WebSocket from its conversation."""
        async with self.lock:
            key = self._resolve_key(
                conversation_id,
                self.active_connections,
            )
            connections = self.active_connections.get(key)
            identities = self.conversation_connection_users.get(key)

            if connections:
                connections.discard(websocket)
                if not connections:
                    self.active_connections.pop(key, None)

            if identities:
                identities.pop(websocket, None)
                if not identities:
                    self.conversation_connection_users.pop(key, None)

        logger.debug("Client disconnected from conversation %s", conversation_id)

    async def connect_user(
        self,
        user_id,
        websocket: WebSocket,
        *,
        accept: bool = True,
    ):
        """Register an authenticated WebSocket for a user's inbox."""
        if accept:
            await websocket.accept()

        key = self._normalized_key(user_id)

        async with self.lock:
            self.active_user_connections.setdefault(key, set()).add(websocket)

        logger.debug("Inbox socket connected for user %s", user_id)

    async def disconnect_user(self, user_id, websocket: WebSocket):
        """Remove a WebSocket from a user's inbox connections."""
        async with self.lock:
            key = self._resolve_key(
                user_id,
                self.active_user_connections,
            )
            connections = self.active_user_connections.get(key)

            if connections:
                connections.discard(websocket)
                if not connections:
                    self.active_user_connections.pop(key, None)

        logger.debug("Inbox socket disconnected for user %s", user_id)

    async def disconnect_all(self):
        """Clear and close every registered WebSocket."""
        async with self.lock:
            all_sockets = set()

            for sockets in self.active_connections.values():
                all_sockets.update(sockets)

            for sockets in self.active_user_connections.values():
                all_sockets.update(sockets)

            self.active_connections.clear()
            self.conversation_connection_users.clear()
            self.active_user_connections.clear()

        for websocket in all_sockets:
            with suppress(Exception):
                await websocket.close(code=1001)

    async def broadcast_local(
        self,
        conversation_id,
        message: dict,
        recipient_user_ids=None,
    ):
        """Send events only to authorized local conversation sockets."""
        async with self.lock:
            key = self._resolve_key(
                conversation_id,
                self.active_connections,
            )
            connections = list(self.active_connections.get(key, set()))
            identities = dict(self.conversation_connection_users.get(key, {}))

        allowed_ids = None
        if recipient_user_ids is not None:
            allowed_ids = {
                self._normalized_key(value)
                for value in recipient_user_ids
            }

        dead_connections = []
        unauthorized_connections = []

        for websocket in connections:
            socket_user_id = identities.get(websocket)

            if allowed_ids is not None and socket_user_id not in allowed_ids:
                unauthorized_connections.append(websocket)
                continue

            try:
                await websocket.send_json(message)
            except (WebSocketDisconnect, RuntimeError, OSError):
                dead_connections.append(websocket)
            except Exception:
                logger.exception(
                    "WebSocket send failed for conversation %s",
                    conversation_id,
                )
                dead_connections.append(websocket)

        for websocket in unauthorized_connections:
            with suppress(Exception):
                await websocket.close(
                    code=4403,
                    reason="Conversation access revoked",
                )
            await self.disconnect(conversation_id, websocket)

        for websocket in dead_connections:
            await self.disconnect(conversation_id, websocket)

    async def disconnect_conversation_user(
        self,
        conversation_id,
        user_id,
        *,
        code: int = 4403,
        reason: str = "Conversation access revoked",
    ):
        """Close one user's sockets for a specific conversation."""
        conversation_key = self._normalized_key(conversation_id)
        target_user_key = self._normalized_key(user_id)

        async with self.lock:
            key = self._resolve_key(
                conversation_id,
                self.active_connections,
            )
            connections = self.active_connections.get(key, set())
            identities = self.conversation_connection_users.get(key, {})

            targets = [
                websocket
                for websocket in list(connections)
                if identities.get(websocket) == target_user_key
            ]

            for websocket in targets:
                connections.discard(websocket)
                identities.pop(websocket, None)

            if not connections:
                self.active_connections.pop(key, None)

            if not identities:
                self.conversation_connection_users.pop(key, None)

        for websocket in targets:
            with suppress(Exception):
                await websocket.close(code=code, reason=reason)

        logger.info(
            "Revoked %s conversation socket(s) for user %s in conversation %s",
            len(targets),
            user_id,
            conversation_key,
        )

    async def broadcast_user_local(self, user_id, message: dict):
        """Send an inbox event to every local socket for one user."""
        async with self.lock:
            key = self._resolve_key(
                user_id,
                self.active_user_connections,
            )
            connections = list(self.active_user_connections.get(key, set()))

        dead_connections = []

        for websocket in connections:
            try:
                await websocket.send_json(message)
            except (WebSocketDisconnect, RuntimeError, OSError):
                dead_connections.append(websocket)
            except Exception:
                logger.exception(
                    "Inbox WebSocket send failed for user %s",
                    user_id,
                )
                dead_connections.append(websocket)

        for websocket in dead_connections:
            await self.disconnect_user(user_id, websocket)

    async def broadcast(self, conversation_id, message: dict):
        """Compatibility alias for broadcast_local."""
        await self.broadcast_local(conversation_id, message)

    async def publish(
        self,
        conversation_id,
        event: dict,
        event_id=None,
        recipient_user_ids=None,
    ):
        """Publish an event to conversation sockets and optional user inboxes."""
        if self.redis is None:
            raise RuntimeError("Redis is not initialized")

        if not isinstance(event, dict):
            raise ValueError("Event must be a dictionary")

        normalized_conversation_id = str(UUID(str(conversation_id)))

        supplied_id = event_id or event.get("event_id")
        normalized_event_id = (
            str(UUID(str(supplied_id)))
            if supplied_id is not None
            else str(uuid4())
        )

        clean_event = dict(event)
        clean_event.pop("event_id", None)

        envelope = {
            "event_id": normalized_event_id,
            "conversation_id": normalized_conversation_id,
            "event": clean_event,
        }

        if recipient_user_ids is not None:
            envelope["recipient_user_ids"] = [
                str(UUID(str(user_id)))
                for user_id in recipient_user_ids
            ]

        await self.redis.publish(
            REDIS_CHANNEL,
            json.dumps(envelope, default=str),
        )

        return normalized_event_id

    async def _listen_for_events(self, pubsub=None):
        """Validate Redis envelopes and fan out to conversations and users."""
        pubsub = pubsub or self.pubsub

        if pubsub is None:
            raise RuntimeError("Redis Pub/Sub is not initialized")

        async for message in pubsub.listen():
            if message.get("type") != "message":
                continue

            raw_data = message.get("data")

            try:
                if isinstance(raw_data, bytes):
                    raw_data = raw_data.decode("utf-8")

                payload = json.loads(raw_data)

                if not isinstance(payload, dict):
                    continue

                event_id = str(UUID(str(payload["event_id"])))
                event = payload.get("event")

                if not isinstance(event, dict):
                    continue

                conversation_id = payload.get("conversation_id")
                if conversation_id is not None:
                    conversation_id = str(UUID(str(conversation_id)))

                recipient_user_ids = payload.get("recipient_user_ids")
                if (
                    recipient_user_ids is not None
                    and not isinstance(recipient_user_ids, list)
                ):
                    continue

                normalized_user_ids = (
                    [
                        str(UUID(str(user_id)))
                        for user_id in recipient_user_ids
                    ]
                    if recipient_user_ids is not None
                    else None
                )

                disconnect_user_ids = payload.get("disconnect_user_ids", [])
                if not isinstance(disconnect_user_ids, list):
                    continue

                normalized_disconnect_ids = [
                    str(UUID(str(user_id)))
                    for user_id in disconnect_user_ids
                ]

                if conversation_id is None and not normalized_user_ids:
                    continue

            except json.JSONDecodeError:
                logger.warning("Ignoring malformed Redis JSON")
                continue
            except (
                ValueError,
                TypeError,
                KeyError,
                UnicodeDecodeError,
            ):
                logger.warning("Ignoring malformed Redis event")
                continue

            if self._is_duplicate(event_id):
                continue

            self._remember_event(event_id)

            outgoing_event = dict(event)
            outgoing_event["event_id"] = event_id

            if conversation_id is not None:
                await self.broadcast_local(
                    conversation_id,
                    outgoing_event,
                    recipient_user_ids=normalized_user_ids,
                )

                # Deliver removal activity before revoking sockets.
                for revoked_user_id in normalized_disconnect_ids:
                    await self.disconnect_conversation_user(
                        conversation_id,
                        revoked_user_id,
                    )

            if normalized_user_ids:
                inbox_event = {
                    "type": "inbox.changed",
                    "conversation_id": conversation_id,
                    "cause": event.get("type", "conversation.updated"),
                    "event_id": event_id,
                }

                for user_id in normalized_user_ids:
                    await self.broadcast_user_local(
                        user_id,
                        inbox_event,
                    )

    def _is_duplicate(self, event_id: str) -> bool:
        return event_id in self.processed_event_ids

    def _remember_event(self, event_id: str):
        self.processed_event_ids[event_id] = None
        self.processed_event_ids.move_to_end(event_id)

        while len(self.processed_event_ids) > MAX_PROCESSED_EVENTS:
            self.processed_event_ids.popitem(last=False)


manager = ConnectionManager()
