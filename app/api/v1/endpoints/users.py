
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
