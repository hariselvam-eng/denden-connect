import asyncio
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.security import decode_access_token
from app.db.session import AsyncSessionLocal
from app.middleware.websocket_rate_limit import (
    allow_websocket_auth,
    allow_websocket_message,
)
from app.models.user import User
from app.repositories import message_repository
from app.schemas.message import MessageCreate, MessageResponse
from app.services import message_service
from app.websockets.events import (
    AUTHENTICATE_EVENT,
    CONNECTED_EVENT,
    ERROR_EVENT,
    MESSAGE_ACK_EVENT,
    MESSAGE_SYNC_EVENT,
    SEND_MESSAGE_EVENT,
    SYNC_COMPLETE_EVENT,
)
from app.websockets.manager import manager

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select

from app.core.redis import redis_client
from app.repositories.conversation_repository import (
    list_user_conversation_ids,
)
from app.services.presence_service import PresenceService

router = APIRouter(tags=["WebSockets"])

SYNC_BATCH_SIZE = 100
PRESENCE_HEARTBEAT_SECONDS = 20
PRESENCE_HEARTBEAT_RETRIES = 3
PRESENCE_HEARTBEAT_RETRY_DELAY_SECONDS = 2


async def _presence_heartbeat(
    presence: PresenceService,
    user_id: UUID,
    connection_id: str,
    websocket: WebSocket,
):
    while True:
        await asyncio.sleep(PRESENCE_HEARTBEAT_SECONDS)

        for attempt in range(PRESENCE_HEARTBEAT_RETRIES + 1):
            try:
                renewed = await presence.heartbeat(
                    user_id,
                    connection_id,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                if attempt >= PRESENCE_HEARTBEAT_RETRIES:
                    try:
                        await websocket.close(
                            code=1013,
                            reason="Presence heartbeat unavailable",
                        )
                    except Exception:
                        pass
                    return

                await asyncio.sleep(
                    PRESENCE_HEARTBEAT_RETRY_DELAY_SECONDS
                )
                continue

            if not renewed:
                try:
                    await websocket.close(
                        code=1013,
                        reason="Presence lease lost",
                    )
                except Exception:
                    pass
                return

            break


async def _broadcast_presence(
    user_id: UUID,
    is_online: bool,
):
    async with AsyncSessionLocal() as session:
        conversation_ids = await list_user_conversation_ids(
            session,
            user_id,
        )

    event = {
        "type": "presence.updated",
        "user_id": str(user_id),
        "is_online": is_online,
        "last_seen_at": (
            None
            if is_online
            else datetime.now(timezone.utc).isoformat()
        ),
    }

    for conversation_id in conversation_ids:
        try:
            await manager.publish(conversation_id, event)
        except Exception:
            # Presence is ancillary; don't break message delivery.
            continue

@router.websocket("/ws/conversations/{conversation_id}")
async def conversation_websocket(
    websocket: WebSocket,
    conversation_id: UUID,
):
    await websocket.accept()

    client_ip = (
        websocket.client.host
        if websocket.client
        else "unknown"
    )

    if not await allow_websocket_auth(client_ip):
        await websocket.close(
            code=4429,
            reason="WebSocket authentication rate limit exceeded",
        )
        return

    authenticated_user_id = None
    username = None
    connected = False

    presence = PresenceService(redis_client)
    presence_connection_id = str(uuid4())
    presence_registered = False
    heartbeat_task = None

    try:
        # 1. Receive authentication and optional recovery cursor.
        try:
            auth_data = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=10,
            )
        except asyncio.TimeoutError:
            await websocket.close(
                code=4408,
                reason="Authentication timeout",
            )
            return
        except (ValueError, TypeError):
            await websocket.close(
                code=4400,
                reason="Malformed authentication payload",
            )
            return

        if (
            not isinstance(auth_data, dict)
            or auth_data.get("type") != AUTHENTICATE_EVENT
            or not isinstance(auth_data.get("access_token"), str)
        ):
            await websocket.close(
                code=4401,
                reason="Authentication required",
            )
            return

        last_received_message_id = None
        cursor_value = auth_data.get(
            "last_received_message_id"
        )

        if cursor_value is not None:
            try:
                last_received_message_id = UUID(
                    str(cursor_value)
                )
            except (
                ValueError,
                TypeError,
                AttributeError,
            ):
                await websocket.close(
                    code=4400,
                    reason="Invalid synchronization cursor",
                )
                return

        # 2. Validate JWT.
        try:
            authenticated_user_id = decode_access_token(
                auth_data["access_token"]
            )
        except (ValueError, TypeError):
            await websocket.close(
                code=4401,
                reason="Invalid access token",
            )
            return

        # 3. Verify active user and conversation membership.
        async with AsyncSessionLocal() as session:
            authenticated_user = await session.get(
                User,
                authenticated_user_id,
            )

            if (
                authenticated_user is None
                or not authenticated_user.is_active
            ):
                await websocket.close(
                    code=4401,
                    reason="Invalid user",
                )
                return

            is_member = (
                await message_repository.is_conversation_member(
                    session,
                    conversation_id,
                    authenticated_user.id,
                )
            )

            if not is_member:
                await websocket.close(
                    code=4403,
                    reason="Conversation access denied",
                )
                return

            username = authenticated_user.username

        # Register this authenticated WebSocket connection in Redis.
        try:
            became_online = await presence.register_connection(
                authenticated_user_id,
                presence_connection_id,
            )
            presence_registered = True

            heartbeat_task = asyncio.create_task(
                _presence_heartbeat(
                    presence,
                    authenticated_user_id,
                    presence_connection_id,
		    websocket,
                ),
                name=f"presence-heartbeat-{presence_connection_id}",
            )

            if became_online:
                await _broadcast_presence(
                    authenticated_user_id,
                    is_online=True,
                )

        except Exception:
            await websocket.close(
                code=1013,
                reason="Presence service temporarily unavailable",
            )
            return

        # 4. Register before recovery.
        # Live events can overlap recovery; clients deduplicate by message ID.
        await manager.connect(
            conversation_id,
            websocket,
            user_id=authenticated_user_id,
            accept=False,
        )
        connected = True

        await websocket.send_json({
            "type": CONNECTED_EVENT,
            "conversation_id": str(conversation_id),
            "user_id": str(authenticated_user_id),
            "username": username,
        })

        # 5. Recover messages missed while disconnected.
        if last_received_message_id is not None:
            sync_cursor = last_received_message_id

            while True:
                async with AsyncSessionLocal() as session:
                    user = await session.get(
                        User,
                        authenticated_user_id,
                    )

                    if user is None or not user.is_active:
                        await websocket.close(
                            code=4401,
                            reason="Invalid user",
                        )
                        return

                    try:
                        page = (
                            await message_service.get_messages_after(
                                session=session,
                                conversation_id=conversation_id,
                                user=user,
                                after_id=sync_cursor,
                                limit=SYNC_BATCH_SIZE,
                            )
                        )
                    except message_service.MessageAccessError:
                        await websocket.close(
                            code=4403,
                            reason="Conversation access denied",
                        )
                        return
                    except message_service.InvalidMessageCursorError:
                        await websocket.close(
                            code=4400,
                            reason="Invalid synchronization cursor",
                        )
                        return

                    messages = page["messages"]
                    has_more = page["has_more"]

                    serialized_messages = [
                        MessageResponse.model_validate(
                            message
                        ).model_dump(mode="json")
                        for message in messages
                    ]

                if serialized_messages:
                    await websocket.send_json({
                        "type": MESSAGE_SYNC_EVENT,
                        "messages": serialized_messages,
                    })

                    sync_cursor = UUID(
                        serialized_messages[-1]["id"]
                    )

                if not has_more:
                    break

            await websocket.send_json({
                "type": SYNC_COMPLETE_EVENT,
                "conversation_id": str(conversation_id),
                "last_received_message_id": str(sync_cursor),
            })

        # 6. Receive messages.
        while True:
            payload = await websocket.receive_json()

            if not isinstance(payload, dict):
                await websocket.send_json({
                    "type": ERROR_EVENT,
                    "detail": "Invalid event format",
                })
                continue

            if payload.get("type") != SEND_MESSAGE_EVENT:
                await websocket.send_json({
                    "type": ERROR_EVENT,
                    "detail": "Unsupported event type",
                })
                continue

            # 7. Rate-limit recognized message attempts.
            # Rejected messages do not reach validation or persistence.
            if not await allow_websocket_message(
                str(authenticated_user_id)
            ):
                await websocket.send_json({
                    "type": ERROR_EVENT,
                    "code": "message_rate_limited",
                    "detail": (
                        "Message rate limit exceeded. "
                        "Try again later."
                    ),
                })
                continue

            # 8. Validate message payload.
            try:
                message_data = MessageCreate(
                    client_message_id=payload.get(
                        "client_message_id"
                    ),
                    content=payload.get("content", ""),
                    reply_to_message_id=payload.get("reply_to_message_id"),
                )
            except ValidationError:
                await websocket.send_json({
                    "type": ERROR_EVENT,
                    "detail": (
                        "Invalid message. Provide a valid "
                        "client_message_id UUID and non-empty content."
                    ),
                })
                continue

            # 9. Persist idempotently with transactional outbox.
            async with AsyncSessionLocal() as session:
                sender = await session.get(
                    User,
                    authenticated_user_id,
                )

                if sender is None or not sender.is_active:
                    await websocket.send_json({
                        "type": ERROR_EVENT,
                        "detail": (
                            "User account is no longer active"
                        ),
                    })
                    await websocket.close(
                        code=4401,
                        reason="Invalid user",
                    )
                    return

                try:
                    message, created = (
                        await message_service.send_message(
                            session=session,
                            conversation_id=conversation_id,
                            sender=sender,
                            client_message_id=(
                                message_data.client_message_id
                            ),
                            content=message_data.content,
                            reply_to_message_id=message_data.reply_to_message_id,
                        )
                    )

                    response = (
                        MessageResponse.model_validate(
                            message
                        ).model_dump(mode="json")
                    )

                except message_service.MessageAccessError:
                    await websocket.send_json({
                        "type": ERROR_EVENT,
                        "detail": "Conversation access denied",
                    })
                    await websocket.close(
                        code=4403,
                        reason="Conversation access denied",
                    )
                    return

                except message_service.InvalidReplyTargetError:
                    await websocket.send_json({
                        "type": ERROR_EVENT,
                        "code": "invalid_reply_target",
                        "detail": "Reply target not found in this conversation",
                    })
                    continue

                except message_service.IdempotencyConflictError:
                    await websocket.send_json({
                        "type": ERROR_EVENT,
                        "code": "idempotency_conflict",
                        "client_message_id": str(
                            message_data.client_message_id
                        ),
                        "detail": (
                            "This client_message_id was already used "
                            "with different content. Use a new UUID "
                            "for a new message."
                        ),
                    })
                    continue

            # 10. ACK durable persistence.
            await websocket.send_json({
                "type": MESSAGE_ACK_EVENT,
                "data": {
                    "message_id": response["id"],
                    "client_message_id": response[
                        "client_message_id"
                    ],
                    "created": created,
                    "created_at": response["created_at"],
                },
            })

            # Redis publication/broadcast happens asynchronously
            # through the transactional outbox worker.

    except WebSocketDisconnect:
        pass

    finally:
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        if connected:
            await manager.disconnect(
                conversation_id,
                websocket,
            )

        if presence_registered and authenticated_user_id is not None:
            try:
                became_offline = await presence.unregister_connection(
                    authenticated_user_id,
                    presence_connection_id,
                )

                if became_offline:
                    last_seen = datetime.now(timezone.utc)

                    async with AsyncSessionLocal() as session:
                        user = await session.get(
                            User,
                            authenticated_user_id,
                        )
                        if user is not None:
                            user.last_seen_at = last_seen
                            await session.commit()

                    await _broadcast_presence(
                        authenticated_user_id,
                        is_online=False,
                    )

            except Exception:
                pass

@router.websocket("/ws/inbox")
async def inbox_websocket(websocket: WebSocket):
    """
    Authenticated user-level socket for inbox and conversation-list updates.

    The first frame must be:
    {
        "type": "authenticate",
        "access_token": "..."
    }
    """
    await websocket.accept()

    client_ip = (
        websocket.client.host
        if websocket.client
        else "unknown"
    )

    if not await allow_websocket_auth(client_ip):
        await websocket.close(
            code=4429,
            reason="WebSocket authentication rate limit exceeded",
        )
        return

    authenticated_user_id = None
    connected = False

    try:
        try:
            auth_data = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=10,
            )
        except asyncio.TimeoutError:
            await websocket.close(
                code=4408,
                reason="Authentication timeout",
            )
            return
        except (ValueError, TypeError):
            await websocket.close(
                code=4400,
                reason="Malformed authentication payload",
            )
            return

        if (
            not isinstance(auth_data, dict)
            or auth_data.get("type") != AUTHENTICATE_EVENT
            or not isinstance(auth_data.get("access_token"), str)
        ):
            await websocket.close(
                code=4401,
                reason="Authentication required",
            )
            return

        try:
            authenticated_user_id = decode_access_token(
                auth_data["access_token"]
            )
        except (ValueError, TypeError):
            await websocket.close(
                code=4401,
                reason="Invalid access token",
            )
            return

        async with AsyncSessionLocal() as session:
            user = await session.get(
                User,
                authenticated_user_id,
            )

            if user is None or not user.is_active:
                await websocket.close(
                    code=4401,
                    reason="Invalid user",
                )
                return

        await manager.connect_user(
            authenticated_user_id,
            websocket,
            accept=False,
        )
        connected = True

        await websocket.send_json({
            "type": "connected",
            "scope": "inbox",
            "user_id": str(authenticated_user_id),
        })

        # Keep the socket alive until the client disconnects.
        # Inbox events are pushed by the Redis listener.
        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        pass

    finally:
        if connected and authenticated_user_id is not None:
            await manager.disconnect_user(
                authenticated_user_id,
                websocket,
            )
