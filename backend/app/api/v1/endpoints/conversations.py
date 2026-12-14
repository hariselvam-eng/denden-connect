
from uuid import UUID

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.conversation import (
    AddParticipantRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationMessageResponse,
    ConversationResponse,
    DirectConversationCreate,
    GroupConversationCreate,
    UpdateConversationRequest,
)
from app.services import conversation_service


class MarkConversationReadRequest(BaseModel):
    last_read_message_id: UUID | None = None


router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
)


def raise_conversation_http_error(exc: Exception):
    if isinstance(exc, conversation_service.ConversationNotFoundError):
        raise HTTPException(404, "Conversation not found.")

    if isinstance(exc, conversation_service.UserNotFoundError):
        raise HTTPException(404, "Active user not found.")

    if isinstance(exc, conversation_service.SelfConversationError):
        raise HTTPException(400, "You cannot create a conversation with yourself.")

    if isinstance(exc, conversation_service.NotConversationParticipantError):
        raise HTTPException(403, "You are not a participant in this conversation.")

    if isinstance(exc, conversation_service.AdminPermissionError):
        raise HTTPException(403, "Group administrator permission required.")

    if isinstance(exc, conversation_service.ParticipantAlreadyExistsError):
        raise HTTPException(409, "User is already a participant.")

    if isinstance(exc, conversation_service.LastAdminRemovalError):
        raise HTTPException(409, "A group must retain at least one administrator.")

    raise exc


@router.post(
    "/direct",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_direct_conversation(
    payload: DirectConversationCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        return await conversation_service.create_direct_conversation(
            session,
            current_user,
            payload.recipient_id,
        )
    except Exception as exc:
        raise_conversation_http_error(exc)


@router.post(
    "/group",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_group_conversation(
    payload: GroupConversationCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        return await conversation_service.create_group_conversation(
            session,
            current_user,
            payload.title,
            payload.participant_ids,
        )
    except Exception as exc:
        raise_conversation_http_error(exc)


@router.get(
    "",
    response_model=ConversationListResponse,
)
async def list_conversations(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    conversations, total = await conversation_service.list_conversations(
        session,
        current_user.id,
        limit,
        offset,
    )

    return ConversationListResponse(
        conversations=conversations,
        total=total,
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
)
async def get_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        return await conversation_service.get_conversation_for_user(
            session,
            conversation_id,
            current_user.id,
        )
    except Exception as exc:
        raise_conversation_http_error(exc)


@router.post(
    "/{conversation_id}/participants",
    response_model=ConversationDetailResponse,
)
async def add_participant(
    conversation_id: UUID,
    payload: AddParticipantRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        return await conversation_service.add_participant(
            session,
            conversation_id,
            current_user.id,
            payload.user_id,
        )
    except Exception as exc:
        raise_conversation_http_error(exc)


@router.delete(
    "/{conversation_id}/participants/{user_id}",
    response_model=ConversationMessageResponse,
)
async def remove_participant(
    conversation_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        await conversation_service.remove_participant(
            session,
            conversation_id,
            current_user.id,
            user_id,
        )
        return ConversationMessageResponse(
            message="Participant removed successfully."
        )
    except Exception as exc:
        raise_conversation_http_error(exc)


@router.patch(
    "/{conversation_id}",
    response_model=ConversationResponse,
)
async def update_conversation(
    conversation_id: UUID,
    payload: UpdateConversationRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        return await conversation_service.update_group_title(
            session,
            conversation_id,
            current_user.id,
            payload.title,
        )
    except Exception as exc:
        raise_conversation_http_error(exc)

@router.post(
    "/{conversation_id}/read",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def mark_conversation_read(
    conversation_id: UUID,
    payload: MarkConversationReadRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    try:
        await conversation_service.mark_conversation_read(
            session,
            conversation_id,
            current_user.id,
            payload.last_read_message_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise_conversation_http_error(exc)
