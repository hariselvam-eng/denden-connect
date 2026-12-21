
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.outbox_event import OutboxEvent
from app.repositories import message_repository
from app.schemas.message import MessageResponse

from sqlalchemy import select, update, func
from app.models import Conversation, ConversationParticipant

from datetime import datetime, timedelta, timezone

MESSAGE_EDIT_WINDOW = timedelta(minutes=15)

class MessageAccessError(Exception):
    pass


class InvalidMessageCursorError(Exception):
    pass


class IdempotencyConflictError(Exception):
    """Raised when an idempotency key is reused with different content."""
    pass

class MessageMutationError(Exception):
    pass

class InvalidReplyTargetError(Exception):
    pass

async def send_message(
    session: AsyncSession,
    conversation_id: UUID,
    sender: User,
    client_message_id: UUID,
    content: str,
    reply_to_message_id: UUID | None = None,
) -> tuple[object, bool]:
    """
    Send a message idempotently.

    Returns:
        (message, created)
        created=True if newly created
        created=False if an identical retry was detected
    """

    try:
        is_member = await message_repository.is_conversation_member(
            session,
            conversation_id,
            sender.id,
        )

        if not is_member:
            raise MessageAccessError(
                "Conversation not found or access denied"
            )

        if reply_to_message_id is not None:
            parent = await message_repository.get_message(
                session, conversation_id, reply_to_message_id
            )
            if parent is None or parent.deleted_at is not None:
                raise InvalidReplyTargetError(
                    "Reply target not found in this conversation"
                )

        try:
            message, created = await message_repository.create_message(
                session=session,
                conversation_id=conversation_id,
                sender_id=sender.id,
                client_message_id=client_message_id,
                content=content.strip(),
                reply_to_message_id=reply_to_message_id,
            )
        except ValueError as exc:
            raise IdempotencyConflictError(str(exc)) from exc

        # Only newly inserted messages should produce an outbox event.
        if created:
            response = MessageResponse.model_validate(message)
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=func.now())
            )
            recipient_result = await session.execute(
                select(ConversationParticipant.user_id).where(
                    ConversationParticipant.conversation_id == conversation_id,
                    ConversationParticipant.removed_at.is_(None),
                )
            )
            recipient_user_ids = [
                str(user_id)
                for user_id in recipient_result.scalars().all()
            ]

            outbox_event = OutboxEvent(
                event_type="message.created",
                aggregate_id=conversation_id,
                payload={
                    "conversation_id": str(conversation_id),
                    "recipient_user_ids": recipient_user_ids,
                    "event": {
                        "type": "message.created",
                        "data": response.model_dump(mode="json"),
                                        },
                },
            )

            session.add(outbox_event)

        # Message + outbox event commit atomically.
        # A duplicate retry creates no additional outbox event.
        await session.commit()

        return message, created

    except Exception:
        await session.rollback()
        raise


async def forward_message(
    session: AsyncSession,
    source_conversation_id: UUID,
    message_id: UUID,
    destination_conversation_id: UUID,
    sender: User,
    client_message_id: UUID,
) -> tuple[object, bool]:
    """Forward a live message into another conversation idempotently."""

    try:
        source_member = await message_repository.is_conversation_member(
            session, source_conversation_id, sender.id
        )
        destination_member = await message_repository.is_conversation_member(
            session, destination_conversation_id, sender.id
        )

        if not source_member or not destination_member:
            raise MessageAccessError(
                "Conversation not found or access denied"
            )

        original = await message_repository.get_message(
            session, source_conversation_id, message_id
        )

        if original is None or original.deleted_at is not None:
            raise MessageMutationError("Source message not found")

        forwarded, created = await message_repository.create_message(
            session=session,
            conversation_id=destination_conversation_id,
            sender_id=sender.id,
            client_message_id=client_message_id,
            content=original.content,
            reply_to_message_id=None,
            forwarded_from_message_id=original.id,
            forwarded_from_sender_id=original.sender_id,
        )

        if created:
            response = MessageResponse.model_validate(forwarded)
            destination_conversation_id

            recipient_result = await session.execute(
                select(ConversationParticipant.user_id).where(
                    ConversationParticipant.conversation_id == destination_conversation_id,
                    ConversationParticipant.removed_at.is_(None),
                )
            )
            recipient_user_ids = [
                str(user_id)
                for user_id in recipient_result.scalars().all()
            ]

            session.add(
                OutboxEvent(
                    event_type="message.forwarded",
                    aggregate_id=destination_conversation_id,
                    payload={
                        "conversation_id": str(destination_conversation_id),
                        "recipient_user_ids": recipient_user_ids,
                        "event": {
                            "type": "message.forwarded",
                            "data": response.model_dump(mode="json"),
                                                },
                    },
                )
            )

        await session.commit()
        return forwarded, created

    except ValueError as exc:
        await session.rollback()
        raise IdempotencyConflictError(str(exc)) from exc
    except Exception:
        await session.rollback()
        raise



async def get_messages(
    session: AsyncSession,
    conversation_id: UUID,
    user: User,
    limit: int = 50,
    before_id: UUID | None = None,
):
    membership = await message_repository.get_membership_for_history(
        session,
        conversation_id,
        user.id,
    )

    if membership is None:
        raise MessageAccessError(
            "Conversation not found or access denied"
        )

    try:
        messages, has_more = await message_repository.get_message_page(
            session=session,
            conversation_id=conversation_id,
            user_id=user.id,
            limit=limit,
            before_id=before_id,
        )

    except ValueError as exc:
        raise InvalidMessageCursorError(str(exc)) from exc
    except PermissionError as exc:
        raise MessageAccessError(str(exc)) from exc

    next_before_id = messages[0].id if messages and has_more else None

    return {
        "messages": messages,
        "next_before_id": next_before_id,
        "has_more": has_more,
    }


async def get_messages_after(
    session: AsyncSession,
    conversation_id: UUID,
    user: User,
    after_id: UUID,
    limit: int = 100,
):
    """Recover messages after a cursor for active members only."""

    is_member = await message_repository.is_conversation_member(
        session,
        conversation_id,
        user.id,
    )

    if not is_member:
        raise MessageAccessError(
            "Conversation not found or access denied"
        )

    try:
        messages, has_more = await message_repository.get_messages_after(
            session=session,
            conversation_id=conversation_id,
            user_id=user.id,
            after_id=after_id,
            limit=limit,
        )
    except ValueError as exc:
        raise InvalidMessageCursorError(str(exc)) from exc
    except PermissionError as exc:
        raise MessageAccessError(str(exc)) from exc

    return {
        "messages": messages,
        "has_more": has_more,
    }


async def mutate_message(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
    user: User,
    *,
    content: str | None = None,
    delete: bool = False,
):
    try:
        is_member = await message_repository.is_conversation_member(
            session, conversation_id, user.id
        )

        if not is_member:
            raise MessageAccessError(
                "Conversation not found or access denied"
            )

        existing = await message_repository.get_message(
            session, conversation_id, message_id
        )

        if existing is None:
            raise MessageMutationError("Message not found")

        if existing.sender_id != user.id:
            raise MessageMutationError(
                "You can only modify your own messages"
            )

        if existing.deleted_at is not None:
            raise MessageMutationError("Message has already been deleted")

        # Apply the 15-minute restriction only to editing.
        if not delete:
            created_at = existing.created_at

            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)

            elapsed = datetime.now(timezone.utc) - created_at

            if elapsed > MESSAGE_EDIT_WINDOW:
                raise MessageMutationError(
                    "Messages can only be edited within 15 minutes of sending."
                )

            if content is None or not content.strip():
                raise MessageMutationError("Content is required")

        if delete:
            message = await message_repository.soft_delete_message(
                session,
                conversation_id,
                message_id,
                user.id,
            )
            event_type = "message.deleted"
        else:
            message = await message_repository.edit_message(
                session,
                conversation_id,
                message_id,
                user.id,
                content.strip(),
            )
            event_type = "message.updated"

        if message is None:
            raise MessageMutationError(
                "Message was concurrently modified"
            )

        event_data = {
            "type": event_type,
            "message_id": str(message.id),
            "conversation_id": str(conversation_id),
            "actor_id": str(user.id),
        }

        if not delete:
            event_data["content"] = message.content
            event_data["edited_at"] = (
                message.edited_at.isoformat()
                if message.edited_at else None
            )

        recipient_result = await session.execute(
            select(ConversationParticipant.user_id).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.removed_at.is_(None),
            )
        )

        recipient_user_ids = [
            str(user_id)
            for user_id in recipient_result.scalars().all()
        ]

        session.add(
            OutboxEvent(
                event_type=event_type,
                aggregate_id=conversation_id,
                payload={
                    "conversation_id": str(conversation_id),
                    "recipient_user_ids": recipient_user_ids,
                    "event": event_data,
                },
            )
        )

        await session.commit()
        return message

    except Exception:
        await session.rollback()
        raise
