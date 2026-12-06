
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Conversation, ConversationParticipant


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
    filters = (
        ConversationParticipant.user_id == user_id,
    )

    count_statement = (
        select(func.count())
        .select_from(ConversationParticipant)
        .where(*filters)
    )

    total = await session.scalar(count_statement)

    statement = (
        select(Conversation)
        .join(
            ConversationParticipant,
            ConversationParticipant.conversation_id == Conversation.id,
        )
        .where(*filters)
        .options(
            selectinload(Conversation.participants)
            .selectinload(ConversationParticipant.user)
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(limit)
        .offset(offset)
    )

    result = await session.execute(statement)

    return list(result.scalars().all()), total or 0
