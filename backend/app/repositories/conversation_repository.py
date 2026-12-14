
from uuid import UUID
from sqlalchemy.orm import aliased
from sqlalchemy import func, select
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
            Message.created_at > func.coalesce(
                membership.last_read_at,
                membership.joined_at,
            ),
        )
        .correlate(Conversation, membership)
        .scalar_subquery()
    )

    statement = (
        select(Conversation, unread_count.label("unread_count"))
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
    for conversation, unread in result.all():
        conversation.unread_count = int(unread or 0)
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
            second.user_id == user_two,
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
        .where(ConversationParticipant.user_id == user_id)
    )

    result = await session.execute(statement)
    return list(result.scalars().all())

