
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.user import (
    PublicUserResponse,
    UserProfileResponse,
    UserProfileUpdate,
    UserSearchResponse,
)
from app.services import user_service
from app.services.user_service import UsernameAlreadyTakenError

from uuid import UUID

from sqlalchemy import select
from redis.exceptions import RedisError

from app.core.redis import redis_client
from app.repositories.conversation_repository import has_shared_conversation
from app.schemas.user import UserPresenceResponse
from app.services.presence_service import PresenceService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Get current user's profile",
)
async def get_my_profile(
    current_user: User = Depends(get_current_user),
):
    return user_service.get_profile(current_user)


@router.patch(
    "/me",
    response_model=UserProfileResponse,
    summary="Update current user's profile",
)
async def update_my_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        return await user_service.update_profile(
            session=session,
            user=current_user,
            username=payload.username,
        )
    except UsernameAlreadyTakenError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This username is already taken.",
        )


@router.get(
    "/search",
    response_model=UserSearchResponse,
    summary="Search users by username",
)
async def search_users(
    q: str = Query(min_length=2, max_length=50),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    users, total = await user_service.find_users(
        session=session,
        query=q,
        limit=limit,
        offset=offset,
    )

    return UserSearchResponse(
        users=[
            PublicUserResponse.model_validate(user)
            for user in users
        ],
        total=total,
    )
@router.get(
    "/{user_id}/presence",
    response_model=UserPresenceResponse,
    summary="Get a user's presence",
)
async def get_user_presence(
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    target_result = await session.execute(
        select(User).where(
            User.id == user_id,
            User.is_active.is_(True),
        )
    )
    target_user = target_result.scalar_one_or_none()

    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    shared = await has_shared_conversation(
        session=session,
        user_one=current_user.id,
        user_two=target_user.id,
    )

    if not shared:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    presence = PresenceService(redis_client)

    try:
        is_online = await presence.is_online(target_user.id)
    except RedisError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Presence service temporarily unavailable.",
        )

    return UserPresenceResponse(
        user_id=target_user.id,
        is_online=is_online,
        last_seen_at=target_user.last_seen_at,
    )