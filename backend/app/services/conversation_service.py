
import hashlib
from datetime import timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Conversation,
    ConversationParticipant,
    User,
)
from app.repositories import conversation_repository
from app.models.outbox_event import OutboxEvent
from app.models.message import Message
from app.schemas.message import MessageResponse


class ConversationNotFoundError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


class SelfConversationError(Exception):
    pass


class NotConversationParticipantError(Exception):
    pass


class AdminPermissionError(Exception):
    pass


class ParticipantAlreadyExistsError(Exception):
    pass


class LastAdminRemovalError(Exception):
    pass



def _group_activity_name(user: User) -> str:
    return user.username


async def _record_group_activity(
    session: AsyncSession,
    conversation_id: UUID,
    actor: User,
    content: str,
    recipient_user_ids: list[UUID],
    disconnect_user_ids: list[UUID] | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        sender_id=actor.id,
        client_message_id=uuid4(),
        content=content,
        message_type="system",
    )
    session.add(message)
    await session.flush()

    response = MessageResponse.model_validate(message)

    session.add(
        OutboxEvent(
            event_type="group.activity.created",
            aggregate_id=conversation_id,
            payload={
                "conversation_id": str(conversation_id),
                "recipient_user_ids": [
                    str(user_id)
                    for user_id in sorted(set(recipient_user_ids), key=str)
                ],
                "disconnect_user_ids": [
                    str(user_id)
                    for user_id in sorted(
                        set(disconnect_user_ids or []), key=str
                    )
                ],
                "event": {
                    "type": "message.created",
                    "data": response.model_dump(mode="json"),
                },
            },
        )
    )
    return message


def _direct_conversation_lock_key(
    user_one: UUID,
    user_two: UUID,
) -> int:
    ordered_ids = sorted([str(user_one), str(user_two)])
    raw = ":".join(ordered_ids).encode("utf-8")
    digest = hashlib.sha256(raw).digest()[:8]
    return int.from_bytes(digest, byteorder="big", signed=True)


async def create_direct_conversation(
    session: AsyncSession,
    creator: User,
    recipient_id: UUID,
) -> Conversation:
    if creator.id == recipient_id:
        raise SelfConversationError

    lock_key = _direct_conversation_lock_key(
        creator.id,
        recipient_id,
    )

    # Serialize creation attempts for this exact pair of users.
    await session.execute(
        select(func.pg_advisory_xact_lock(lock_key))
    )

    recipient = await session.get(User, recipient_id)

    if recipient is None or not recipient.is_active:
        await session.rollback()
        raise UserNotFoundError

    existing = await conversation_repository.find_direct_conversation(
        session,
        creator.id,
        recipient_id,
    )

    if existing is not None:
        await session.commit()
        return await conversation_repository.get_conversation(
            session,
            existing.id,
        )

    conversation = Conversation(
        created_by_id=creator.id,
        type="direct",
        title=None,
    )

    session.add(conversation)
    await session.flush()

    session.add_all(
        [
            ConversationParticipant(
                conversation_id=conversation.id,
                user_id=creator.id,
                role="admin",
            ),
            ConversationParticipant(
                conversation_id=conversation.id,
                user_id=recipient_id,
                role="member",
            ),
        ]
    )

    await session.commit()

    return await conversation_repository.get_conversation(
        session,
        conversation.id,
    )


async def create_group_conversation(
    session: AsyncSession,
    creator: User,
    title: str,
    participant_ids: list[UUID],
) -> Conversation:
    all_user_ids = set(participant_ids)
    all_user_ids.add(creator.id)

    result = await session.execute(
        select(User).where(
            User.id.in_(all_user_ids),
            User.is_active.is_(True),
        )
    )
    active_users = list(result.scalars().all())

    if len(active_users) != len(all_user_ids):
        raise UserNotFoundError

    conversation = Conversation(
        created_by_id=creator.id,
        type="group",
        title=title.strip(),
    )

    session.add(conversation)
    await session.flush()

    memberships = []

    for user_id in all_user_ids:
        memberships.append(
            ConversationParticipant(
                conversation_id=conversation.id,
                user_id=user_id,
                role="admin" if user_id == creator.id else "member",
            )
        )

    session.add_all(memberships)

    await _record_group_activity(
        session,
        conversation.id,
        creator,
        f"{_group_activity_name(creator)} created the group.",
        list(all_user_ids),
    )

    # Notify every participant that a new group was created.
    # This event is committed atomically with the group and memberships.
    session.add(
        OutboxEvent(
            event_type="conversation.created",
            aggregate_id=conversation.id,
            payload={
                "conversation_id": str(conversation.id),
                "recipient_user_ids": [
                    str(user_id) for user_id in sorted(all_user_ids, key=str)
                ],
                "event": {
                    "type": "conversation.created",
                    "data": {
                        "conversation_id": str(conversation.id),
                        "title": conversation.title,
                        "created_by_id": str(creator.id),
                        "participant_user_ids": [
                            str(user_id) for user_id in sorted(all_user_ids, key=str)
                        ],
                    },
                },
            },
        )
    )

    await session.commit()

    return await conversation_repository.get_conversation(
        session,
        conversation.id,
    )


async def get_conversation_for_user(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
) -> Conversation:
    conversation = await conversation_repository.get_conversation(
        session,
        conversation_id,
    )

    if conversation is None:
        raise ConversationNotFoundError

    membership = await conversation_repository.get_membership(
        session,
        conversation_id,
        user_id,
    )

    if membership is None:
        raise NotConversationParticipantError

    return conversation


async def list_conversations(
    session: AsyncSession,
    user_id: UUID,
    limit: int,
    offset: int,
):
    return await conversation_repository.list_user_conversations(
        session=session,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )


async def add_participant(
    session: AsyncSession,
    conversation_id: UUID,
    actor_id: UUID,
    new_user_id: UUID,
) -> Conversation:
    conversation = await conversation_repository.get_conversation(
        session,
        conversation_id,
    )

    if conversation is None:
        raise ConversationNotFoundError

    actor_membership = await conversation_repository.get_membership(
        session,
        conversation_id,
        actor_id,
    )

    if actor_membership is None:
        raise NotConversationParticipantError

    if actor_membership.removed_at is not None:
        raise NotConversationParticipantError

    if conversation.type != "group" or actor_membership.role != "admin":
        raise AdminPermissionError

    if actor_id == new_user_id:
        raise ParticipantAlreadyExistsError

    existing_membership = await conversation_repository.get_membership(
        session,
        conversation_id,
        new_user_id,
    )

    if existing_membership is not None and existing_membership.removed_at is None:
        raise ParticipantAlreadyExistsError

    new_user = await session.get(User, new_user_id)

    if new_user is None or not new_user.is_active:
        raise UserNotFoundError

    actor = await session.get(User, actor_id)
    if actor is None:
        raise UserNotFoundError

    if existing_membership is None:
        membership = ConversationParticipant(
            conversation_id=conversation_id,
            user_id=new_user_id,
            role="member",
        )
        session.add(membership)
    else:
        membership = existing_membership
        membership.role = "member"
        membership.joined_at = func.now()
        membership.removed_at = None
        membership.removed_by = None
        membership.last_read_at = None
        membership.last_read_message_id = None

    await session.flush()

    recipient_result = await session.execute(
        select(ConversationParticipant.user_id).where(
            ConversationParticipant.conversation_id == conversation_id,
            ConversationParticipant.removed_at.is_(None),
        )
    )
    recipients = list(recipient_result.scalars().all())

    await _record_group_activity(
        session,
        conversation_id,
        actor,
        f"{_group_activity_name(actor)} added "
        f"{_group_activity_name(new_user)} to the group.",
        recipients,
    )

    await session.commit()

    return await conversation_repository.get_conversation(
        session,
        conversation_id,
    )

async def remove_participant(
    session: AsyncSession,
    conversation_id: UUID,
    actor_id: UUID,
    target_user_id: UUID,
) -> None:
    conversation = await conversation_repository.get_conversation(
        session,
        conversation_id,
    )

    if conversation is None:
        raise ConversationNotFoundError

    actor_membership = await conversation_repository.get_membership(
        session,
        conversation_id,
        actor_id,
    )

    if actor_membership is None:
        raise NotConversationParticipantError

    if actor_membership.removed_at is not None:
        raise NotConversationParticipantError

    if conversation.type != "group" or actor_membership.role != "admin":
        raise AdminPermissionError

    target_membership = await conversation_repository.get_membership(
        session,
        conversation_id,
        target_user_id,
    )

    if target_membership is None or target_membership.removed_at is not None:
        raise NotConversationParticipantError

    if target_membership.role == "admin":
        admin_count = await session.scalar(
            select(func.count()).select_from(ConversationParticipant).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.role == "admin",
                ConversationParticipant.removed_at.is_(None),
            )
        )

        if (admin_count or 0) <= 1:
            raise LastAdminRemovalError

    actor = await session.get(User, actor_id)
    target = await session.get(User, target_user_id)

    if actor is None or target is None:
        raise UserNotFoundError

    recipient_result = await session.execute(
        select(ConversationParticipant.user_id).where(
            ConversationParticipant.conversation_id == conversation_id,
            ConversationParticipant.removed_at.is_(None),
        )
    )
    recipients = list(recipient_result.scalars().all())

    if target_user_id not in recipients:
        recipients.append(target_user_id)

    removal_message = await _record_group_activity(
        session,
        conversation_id,
        actor,
        f"{_group_activity_name(actor)} removed "
        f"{_group_activity_name(target)} from the group.",
        recipients,
        disconnect_user_ids=[target_user_id],
    )

    target_membership.removed_at = removal_message.created_at
    target_membership.removed_by = actor_id

    await session.commit()

async def update_group_title(
    session: AsyncSession,
    conversation_id: UUID,
    actor_id: UUID,
    title: str,
) -> Conversation:
    conversation = await conversation_repository.get_conversation(
        session,
        conversation_id,
    )

    if conversation is None:
        raise ConversationNotFoundError

    membership = await conversation_repository.get_membership(
        session,
        conversation_id,
        actor_id,
    )

    if membership is None:
        raise NotConversationParticipantError

    if membership.removed_at is not None:
        raise NotConversationParticipantError

    if conversation.type != "group" or membership.role != "admin":
        raise AdminPermissionError

    actor = await session.get(User, actor_id)

    if actor is None:
        raise UserNotFoundError

    old_title = conversation.title
    new_title = title.strip()

    if not new_title:
        raise ValueError("Group title cannot be empty.")

    if old_title != new_title:
        recipient_result = await session.execute(
            select(ConversationParticipant.user_id).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.removed_at.is_(None),
            )
        )
        recipients = list(recipient_result.scalars().all())

        conversation.title = new_title

        await _record_group_activity(
            session,
            conversation_id,
            actor,
            f"{_group_activity_name(actor)} changed the group name "
            f"from {old_title} to {new_title}.",
            recipients,
        )

    await session.commit()

    return await conversation_repository.get_conversation(
        session,
        conversation_id,
    )

async def mark_conversation_read(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
    last_read_message_id: UUID | None,
):
    try:
        membership = await conversation_repository.get_membership(
            session,
            conversation_id,
            user_id,
        )

        if membership is None:
            raise NotConversationParticipantError

        if membership.removed_at is not None:
            raise NotConversationParticipantError

        previous_last_read_at = membership.last_read_at
        previous_last_read_message_id = membership.last_read_message_id

        membership = await conversation_repository.mark_conversation_read(
            session,
            conversation_id,
            user_id,
            last_read_message_id,
        )

        cursor_advanced = (
            membership.last_read_message_id is not None
            and membership.last_read_message_id != previous_last_read_message_id
            and (
                previous_last_read_at is None
                or membership.last_read_at >= previous_last_read_at
            )
        )

        if cursor_advanced:
            session.add(
                OutboxEvent(
                    event_type="conversation.read",
                    aggregate_id=conversation_id,
                    payload={
                        "conversation_id": str(conversation_id),
                        "event": {
                            "type": "conversation.read",
                            "data": {
                                "conversation_id": str(conversation_id),
                                "user_id": str(user_id),
                                "last_read_at": membership.last_read_at.isoformat(),
                                "last_read_message_id": str(membership.last_read_message_id),
                            },
                        },
                    },
                )
            )

        await session.commit()
        return membership

    except Exception:
        await session.rollback()
        raise
