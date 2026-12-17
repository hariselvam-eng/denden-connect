
from uuid import UUID
from sqlalchemy.orm import aliased
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Conversation, ConversationParticipant, Message



async def get_conversation(session, conversation_id):
    statement = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(
            selectinload(Conversation.participants).selectinload(
                ConversationParticipant.user
            )
        )
        .execution_options(populate_existing=True)
    )

    result = await session.execute(statement)
    return result.scalar_one_or_none()



async def get_membership(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
) -> ConversationParticipant | None:
    statement = select(ConversationParticipant).where(
        ConversationParticipant.conversation_id == conversation_id,
        ConversationParticipant.user_id == user_id,
    )

    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def find_direct_conversation(
    session: AsyncSession,
    user_one: UUID,
    user_two: UUID,
) -> Conversation | None:
    statement = (
        select(Conversation)
        .join(ConversationParticipant)
        .where(
            Conversation.type == "direct",
            ConversationParticipant.user_id.in_([user_one, user_two]),
        )
        .group_by(Conversation.id)
        .having(func.count(ConversationParticipant.user_id) == 2)
        .limit(1)
    )

    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def list_user_conversations(
    session: AsyncSession,
    user_id: UUID,
    limit: int,
    offset: int,
):
    membership = aliased(ConversationParticipant)

    count_statement = (
        select(func.count())
        .select_from(ConversationParticipant)
        .where(ConversationParticipant.user_id == user_id)
    )
    total = await session.scalar(count_statement)

    unread_count = (
        select(func.count(Message.id))
        .where(
            Message.conversation_id == Conversation.id,
            Message.sender_id != user_id,
            Message.deleted_at.is_(None),
            Message.created_at >= membership.joined_at,
            or_(
                membership.removed_at.is_(None),
                Message.created_at <= membership.removed_at,
            ),
            or_(
                and_(
                    membership.last_read_message_id.is_not(None),
                    or_(
                        Message.created_at > membership.last_read_at,
                        and_(
                            Message.created_at == membership.last_read_at,
                            Message.id > membership.last_read_message_id,
                        ),
                    ),
                ),
                and_(
                    membership.last_read_message_id.is_(None),
                    Message.created_at > func.coalesce(
                        membership.last_read_at,
                        membership.joined_at,
                    ),
                ),
            ),
        )
        .correlate(Conversation, membership)
        .scalar_subquery()
    )
    latest_message = (
        select(Message)
        .where(
            Message.conversation_id == Conversation.id,
            Message.created_at >= membership.joined_at,
            or_(
                membership.removed_at.is_(None),
                Message.created_at <= membership.removed_at,
            ),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )
    last_message_preview = (
        select(Message.content)
        .where(
            Message.conversation_id == Conversation.id,
            Message.created_at >= membership.joined_at,
            or_(
                membership.removed_at.is_(None),
                Message.created_at <= membership.removed_at,
            ),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )

    last_message_at = (
        select(Message.created_at)
        .where(
            Message.conversation_id == Conversation.id,
            Message.created_at >= membership.joined_at,
            or_(
                membership.removed_at.is_(None),
                Message.created_at <= membership.removed_at,
            ),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )

    last_message_deleted = (
        select(Message.deleted_at.is_not(None))
        .where(
            Message.conversation_id == Conversation.id,
            Message.created_at >= membership.joined_at,
            or_(
                membership.removed_at.is_(None),
                Message.created_at <= membership.removed_at,
            ),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )
    statement = (
            select(
        Conversation,
        membership.removed_at.label("membership_removed_at"),
        unread_count.label("unread_count"),
        last_message_preview.label("last_message_preview"),
        last_message_at.label("last_message_at"),
        last_message_deleted.label("last_message_deleted"),
    )
        .join(
            membership,
            membership.conversation_id == Conversation.id,
        )
        .where(membership.user_id == user_id)
        .options(
            selectinload(Conversation.participants)
            .selectinload(ConversationParticipant.user)
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(limit)
        .offset(offset)
    )

    result = await session.execute(statement)

    conversations = []
    for conversation, membership_removed_at, unread, preview, message_at, deleted in result.all():
        conversation.is_removed = membership_removed_at is not None
        conversation.removed_at = membership_removed_at
        conversation.unread_count = int(unread or 0)
        conversation.last_message_preview = preview
        conversation.last_message_at = message_at
        conversation.last_message_deleted = bool(deleted or False)
        conversations.append(conversation)

    return conversations, total or 0


async def has_shared_conversation(
    session: AsyncSession,
    user_one: UUID,
    user_two: UUID,
) -> bool:
    first = aliased(ConversationParticipant)
    second = aliased(ConversationParticipant)

    statement = (
        select(first.conversation_id)
        .join(
            second,
            first.conversation_id == second.conversation_id,
        )
        .where(
            first.user_id == user_one,
            first.removed_at.is_(None),
            second.user_id == user_two,
            second.removed_at.is_(None),
        )
        .limit(1)
    )

    result = await session.execute(statement)
    return result.scalar_one_or_none() is not None


async def list_user_conversation_ids(
    session: AsyncSession,
    user_id: UUID,
) -> list[UUID]:
    statement = (
        select(ConversationParticipant.conversation_id)
        .where(
            ConversationParticipant.user_id == user_id,
            ConversationParticipant.removed_at.is_(None),
        )
    )

    result = await session.execute(statement)
    return list(result.scalars().all())



async def mark_conversation_read(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
    last_read_message_id: UUID | None,
):
    membership = await get_membership(
        session,
        conversation_id,
        user_id,
    )

    if membership is None:
        return None

    # An empty loaded page must not advance or clear the read cursor.
    if last_read_message_id is None:
        return membership

    # Validate the requested cursor message.
    message = await session.scalar(
        select(Message).where(
            Message.id == last_read_message_id,
            Message.conversation_id == conversation_id,
            Message.deleted_at.is_(None),
        )
    )

    if message is None:
        raise ValueError(
            "Read cursor message is not in this conversation or is deleted"
        )

    # Retrieve the currently stored cursor message.
    current = None

    if membership.last_read_message_id is not None:
        current = await session.scalar(
            select(Message).where(
                Message.id == membership.last_read_message_id,
                Message.conversation_id == conversation_id,
            )
        )

        # Do not silently regress if the stored cursor is inconsistent.
        if current is None:
            raise ValueError(
                "Stored read cursor message no longer exists"
            )

    # Prevent cursor regression using timestamp and UUID tie-breaker.
    if current is not None and (
        message.created_at < current.created_at
        or (
            message.created_at == current.created_at
            and message.id <= current.id
        )
    ):
        return membership

    # Advance the cursor.
    membership.last_read_at = message.created_at
    membership.last_read_message_id = message.id

    await session.flush()

    return membership
