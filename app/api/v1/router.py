
from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    conversations,
    messages,
    users,
    websocket,
)
from app.core.dependencies import get_current_user
from app.api.v1.endpoints import message_reactions
api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(conversations.router)
api_router.include_router(messages.router)
api_router.include_router(websocket.router)
api_router.include_router(message_reactions.router)