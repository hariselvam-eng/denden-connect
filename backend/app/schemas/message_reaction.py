from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ReactionRequest(BaseModel):
    emoji: str = Field(min_length=1, max_length=32)

    @field_validator("emoji")
    @classmethod
    def validate_emoji(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Emoji cannot be empty")

        if len(value) > 32:
            raise ValueError("Emoji is too long")

        if any(ord(char) < 32 for char in value):
            raise ValueError("Invalid emoji input")

        return value


class ReactionAggregate(BaseModel):
    emoji: str
    count: int
    reacted_by_me: bool


class ReactionResponse(BaseModel):
    message_id: UUID
    emoji: str
    count: int
    reacted_by_me: bool
    changed: bool


class MessageReactionsResponse(BaseModel):
    message_id: UUID
    reactions: list[ReactionAggregate]