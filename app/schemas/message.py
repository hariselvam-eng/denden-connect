from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MessageCreate(BaseModel):
    reply_to_message_id: UUID | None = None

    client_message_id: UUID
    content: str = Field(min_length=1, max_length=10000)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Message content cannot be empty")

        return value


class MessageResponse(BaseModel):
    reply_to_message_id: UUID | None
    forwarded_from_message_id: UUID | None = None
    forwarded_from_sender_id: UUID | None = None
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    sender_id: UUID
    client_message_id: UUID
    content: str
    message_type: str
    created_at: datetime
    edited_at: datetime | None
    deleted_at: datetime | None


class MessagePageResponse(BaseModel):
    messages: list[MessageResponse]
    next_before_id: UUID | None
    has_more: bool

class MessageEditRequest(BaseModel):
    content: str = Field(min_length=1, max_length=10000)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message content cannot be blank")
        return value

class ForwardMessageRequest(BaseModel):
    destination_conversation_id: UUID
    client_message_id: UUID
