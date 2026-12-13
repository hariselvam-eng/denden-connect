from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.message_reaction import (
    ReactionRequest,
    ReactionResponse,
    MessageReactionsResponse,
)
from app.services.message_reaction_service import (
    mutate_reaction,
    get_reactions,
    ReactionAccessError,
    ReactionMessageNotFound,
)

# Replace with the exact dependency used by your existing message endpoints.
from app.core.dependencies import get_current_user

router = APIRouter(
    prefix="/conversations/{conversation_id}/messages/{message_id}/reactions",
    tags=["Message Reactions"],
)


@router.post("", response_model=ReactionResponse)
async def add_message_reaction(
    conversation_id: UUID,
    message_id: UUID,
    request: ReactionRequest,
    session: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        return await mutate_reaction(
            session,
            conversation_id,
            message_id,
            current_user.id,
            request.emoji,
            add=True,
        )
    except ReactionAccessError:
        raise HTTPException(status_code=404, detail="Message not found")
    except ReactionMessageNotFound:
        raise HTTPException(status_code=404, detail="Message not found")


@router.delete("", response_model=ReactionResponse)
async def remove_message_reaction(
    conversation_id: UUID,
    message_id: UUID,
    request: ReactionRequest,
    session: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        return await mutate_reaction(
            session,
            conversation_id,
            message_id,
            current_user.id,
            request.emoji,
            add=False,
        )
    except ReactionAccessError:
        raise HTTPException(status_code=404, detail="Message not found")
    except ReactionMessageNotFound:
        raise HTTPException(status_code=404, detail="Message not found")


@router.get("", response_model=MessageReactionsResponse)
async def list_message_reactions(
    conversation_id: UUID,
    message_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        reactions = await get_reactions(
            session,
            conversation_id,
            message_id,
            current_user.id,
        )

        return {
            "message_id": message_id,
            "reactions": reactions,
        }
    except (ReactionAccessError, ReactionMessageNotFound):
        raise HTTPException(status_code=404, detail="Message not found")