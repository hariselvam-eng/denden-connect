
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from sqlalchemy import func, or_, select

async def get_user_by_id(
    session: AsyncSession,
    user_id: UUID,
) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_username(
    session: AsyncSession,
    username: str,
) -> User | None:
    statement = select(User).where(User.username == username)
    result = await session.execute(statement)
    return result.scalar_one_or_none()



async def search_users(
    session: AsyncSession,
    query: str,
    limit: int,
    offset: int,
) -> tuple[list[User], int]:
    normalized_query = query.strip().lower()

    escaped_query = (
        normalized_query.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    search_pattern = f"%{escaped_query}%"

    filters = (
        User.is_active.is_(True),
        or_(
            User.username.ilike(search_pattern, escape="\\"),
            func.lower(User.email) == normalized_query,
        ),
    )

    count_statement = (
        select(func.count())
        .select_from(User)
        .where(*filters)
    )

    total = await session.scalar(count_statement)

    users_statement = (
        select(User)
        .where(*filters)
        .order_by(User.username.asc())
        .limit(limit)
        .offset(offset)
    )

    result = await session.execute(users_statement)

    return list(result.scalars().all()), total or 0

