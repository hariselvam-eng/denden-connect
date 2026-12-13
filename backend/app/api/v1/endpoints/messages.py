
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.message import (
    MessageCreate,
    MessagePageResponse,
    MessageResponse,
)
from app.services import message_service
from app.schemas.message import MessageEditRequest, ForwardMessageRequest

router = APIRouter(
    prefix="/conversations/{conversation_id}/messages",
    tags=["Messages"],
)


@router.post(
    "",
    response_model=MessageResponse,
)
async def create_message(
    conversation_id: UUID,
    payload: MessageCreate,
    response: Response,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        message, created = await message_service.send_message(
            session=session,
            conversation_id=conversation_id,
            sender=current_user,
            client_message_id=payload.client_message_id,
            content=payload.content,
            reply_to_message_id=payload.reply_to_message_id,
        )

        response.status_code = (
            status.HTTP_201_CREATED
            if created
            else status.HTTP_200_OK
        )

        return message

    except message_service.MessageAccessError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except message_service.InvalidReplyTargetError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except message_service.IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "",
    response_model=MessagePageResponse,
)
async def list_messages(
    conversation_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    before_id: UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return await message_service.get_messages(
            session=session,
            conversation_id=conversation_id,
            user=current_user,
            limit=limit,
            before_id=before_id,
        )

    except message_service.MessageAccessError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except message_service.InvalidMessageCursorError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/{message_id}/forward", response_model=MessageResponse)
async def forward_message(
    conversation_id: UUID,
    message_id: UUID,
    payload: ForwardMessageRequest,
    response: Response,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        forwarded, created = await message_service.forward_message(
            session=session,
            source_conversation_id=conversation_id,
            message_id=message_id,
            destination_conversation_id=payload.destination_conversation_id,
            sender=current_user,
            client_message_id=payload.client_message_id,
        )

        response.status_code = (
            status.HTTP_201_CREATED
            if created
            else status.HTTP_200_OK
        )
        return forwarded

    except message_service.MessageAccessError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except message_service.MessageMutationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except message_service.IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

@router.patch("/{message_id}", response_model=MessageResponse)
async def edit_message(
    conversation_id: UUID,
    message_id: UUID,
    payload: MessageEditRequest,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return await message_service.mutate_message(
            session,
            conversation_id,
            message_id,
            current_user,
            content=payload.content,
        )
    except message_service.MessageAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except message_service.MessageMutationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.delete("/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(
    conversation_id: UUID,
    message_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        await message_service.mutate_message(
            session,
            conversation_id,
            message_id,
            current_user,
            delete=True,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except message_service.MessageAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except message_service.MessageMutationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc