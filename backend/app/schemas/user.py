
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PublicUserResponse(BaseModel):
    id: UUID
    username: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserProfileResponse(PublicUserResponse):
    email: str
    is_active: bool
    is_verified: bool
    last_seen_at: datetime | None


class UserProfileUpdate(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_]+$",
    )

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()

class UserSearchResponse(BaseModel):
    users: list[PublicUserResponse]
    total: int

class UserPresenceResponse(BaseModel):
    user_id: UUID
    is_online: bool
    last_seen_at: datetime | None