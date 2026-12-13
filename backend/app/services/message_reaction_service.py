from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message
from app.models.outbox_event import OutboxEvent
from app.models.conversation_participant import ConversationParticipant
from app.repositories import message_reaction_repository as reaction_repo


class ReactionAccessError(Exception):
    pass


class ReactionMessageNotFound(Exception):
    pass


async def _validate_access(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
    user_id: UUID,
):
    membership = await session.execute(
        select(ConversationParticipant.user_id).where(
            ConversationParticipant.conversation_id == conversation_id,
            ConversationParticipant.user_id == user_id,
        )
    )

    if membership.scalar_one_or_none() is None:
        raise ReactionAccessError()

    result = await session.execute(
        select(Message).where(
            Message.id == message_id,
            Message.conversation_id == conversation_id,
            Message.deleted_at.is_(None),
        )
    )

    message = result.scalar_one_or_none()

    if message is None:
        raise ReactionMessageNotFound()

    return message


async def mutate_reaction(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
    user_id: UUID,
    emoji: str,
    add: bool,
):
    try:
        await _validate_access(
            session,
            conversation_id,
            message_id,
            user_id,
        )

        if add:
            changed = await reaction_repo.add_reaction(
                session,
                message_id,
                user_id,
                emoji,
            )
            event_type = "message.reaction_added"
        else:
            changed = await reaction_repo.remove_reaction(
                session,
                message_id,
                user_id,
                emoji,
            )
            event_type = "message.reaction_removed"

        if changed:
            event = OutboxEvent(
                event_type=event_type,
                aggregate_id=message_id,
                payload={
                    "conversation_id": str(conversation_id),
                    "event": {
                        "type": event_type,
                        "message_id": str(message_id),
                        "user_id": str(user_id),
                        "emoji": emoji,
                    },
                },
            )

            session.add(event)

        count = await reaction_repo.get_reaction_count(
            session,
            message_id,
            emoji,
        )

        reacted_by_me = await reaction_repo.has_reaction(
            session,
            message_id,
            user_id,
            emoji,
        )

        await session.commit()

        return {
            "message_id": message_id,
            "emoji": emoji,
            "count": count,
            "reacted_by_me": reacted_by_me,
            "changed": changed,
        }

    except Exception:
        await session.rollback()
        raise


async def get_reactions(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
    user_id: UUID,
):
    await _validate_access(
        session,
        conversation_id,
        message_id,
        user_id,
    )

    return await reaction_repo.get_reaction_aggregates(
        session,
        message_id,
        user_id,
    )
