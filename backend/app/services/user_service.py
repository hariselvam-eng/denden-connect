
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.repositories import user_repository


class UsernameAlreadyTakenError(Exception):
    pass



def get_profile(user: User) -> User:
    return user



async def update_profile(
    session: AsyncSession,
    user: User,
    username: str,
) -> User:
    normalized_username = username.strip().lower()

    if user.username == normalized_username:
        return user

    existing_user = await user_repository.get_user_by_username(
        session,
        normalized_username,
    )

    if existing_user is not None and existing_user.id != user.id:
        raise UsernameAlreadyTakenError

    user.username = normalized_username

    try:
        await session.commit()
        await session.refresh(user)
    except IntegrityError as exc:
        await session.rollback()
        raise UsernameAlreadyTakenError from exc

    return user


async def find_users(
    session: AsyncSession,
    query: str,
    limit: int,
    offset: int,
) -> tuple[list[User], int]:
    return await user_repository.search_users(
        session=session,
        query=query.strip(),
        limit=limit,
        offset=offset,
    )
