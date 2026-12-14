from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message_reaction import MessageReaction


async def add_reaction(
    session: AsyncSession,
    message_id: UUID,
    user_id: UUID,
    emoji: str,
) -> bool:
    stmt = (
        insert(MessageReaction)
        .values(
            message_id=message_id,
            user_id=user_id,
            emoji=emoji,
        )
        .on_conflict_do_nothing(
            constraint="uq_message_reaction_user_emoji"
        )
        .returning(MessageReaction.id)
    )

    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def remove_reaction(
    session: AsyncSession,
    message_id: UUID,
    user_id: UUID,
    emoji: str,
) -> bool:
    stmt = (
        delete(MessageReaction)
        .where(
            MessageReaction.message_id == message_id,
            MessageReaction.user_id == user_id,
            MessageReaction.emoji == emoji,
        )
        .returning(MessageReaction.id)
    )

    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def get_reaction_count(
    session: AsyncSession,
    message_id: UUID,
    emoji: str,
) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(MessageReaction)
        .where(
            MessageReaction.message_id == message_id,
            MessageReaction.emoji == emoji,
        )
    )

    return result.scalar_one()


async def get_reaction_aggregates(
    session: AsyncSession,
    message_id: UUID,
    user_id: UUID,
) -> list[dict]:
    stmt = (
        select(
            MessageReaction.emoji,
            func.count(MessageReaction.id).label("count"),
            func.bool_or(
                MessageReaction.user_id == user_id
            ).label("reacted_by_me"),
        )
        .where(MessageReaction.message_id == message_id)
        .group_by(MessageReaction.emoji)
        .order_by(MessageReaction.emoji)
    )

    result = await session.execute(stmt)

    return [
        {
            "emoji": row.emoji,
            "count": row.count,
            "reacted_by_me": row.reacted_by_me,
        }
        for row in result
    ]
async def has_reaction(
    session: AsyncSession,
    message_id: UUID,
    user_id: UUID,
    emoji: str,
) -> bool:
    result = await session.execute(
        select(MessageReaction.id).where(
            MessageReaction.message_id == message_id,
            MessageReaction.user_id == user_id,
            MessageReaction.emoji == emoji,
        )
    )
    return result.scalar_one_or_none() is not None
