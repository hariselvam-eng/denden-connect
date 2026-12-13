
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "DEN DEN CONNECT"

    ENVIRONMENT: Literal["development", "test", "production"] = "development"

    DATABASE_URL: str
    REDIS_URL: str

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: Literal["HS256"] = "HS256"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, gt=0)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=30, gt=0)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.ENVIRONMENT == "production":
            secret = self.JWT_SECRET_KEY

            if len(secret) < 43:
                raise ValueError(
                    "Production JWT_SECRET_KEY must be at least 43 characters (use a random 32-byte+ secret)."
                )

            forbidden = {
                "REPLACE_WITH_A_RANDOM_SECRET",
                "changeme",
                "secret",
                "your-secret-key",
                "password",
                "0123456789012345678901234567890123456789012",
            }

            if secret.strip().lower() in {
                value.lower() for value in forbidden
            }:
                raise ValueError(
                    "Production JWT_SECRET_KEY must not be a placeholder."
                )

        return self


settings = Settings()
