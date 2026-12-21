
from datetime import datetime
from uuid import UUID

from pydantic import (
    AliasPath,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
    field_validator,
)


class DirectConversationCreate(BaseModel):
    recipient_id: UUID


class GroupConversationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    participant_ids: list[UUID] = Field(min_length=1, max_length=99)

    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            raise ValueError("Group title cannot be blank.")
        return value

    @model_validator(mode="after")
    def validate_participants(self):
        if len(self.participant_ids) != len(set(self.participant_ids)):
            raise ValueError("Duplicate participants are not allowed.")
        return self




class ParticipantResponse(BaseModel):
    user_id: UUID
    username: str = Field(
        validation_alias=AliasPath("user", "username")
    )
    role: str
    joined_at: datetime
    last_read_at: datetime | None = None
    last_read_message_id: UUID | None = None
    removed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)



class ConversationResponse(BaseModel):
    id: UUID
    type: str
    title: str | None
    created_by_id: UUID
    created_at: datetime
    updated_at: datetime
    unread_count: int = 0
    is_removed: bool = False
    removed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    last_message_deleted: bool = False

class ConversationDetailResponse(ConversationResponse):
    participants: list[ParticipantResponse]


class ConversationListResponse(BaseModel):
    conversations: list[ConversationDetailResponse]
    total: int


class AddParticipantRequest(BaseModel):
    user_id: UUID


class UpdateConversationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)

    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            raise ValueError("Group title cannot be blank.")
        return value


class ConversationMessageResponse(BaseModel):
    message: str

