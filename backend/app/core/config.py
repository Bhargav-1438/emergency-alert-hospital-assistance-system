"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_UNSAFE_JWT_SECRET = "DEV_ONLY_UNSAFE_CHANGE_ME_BEFORE_PRODUCTION"
MIN_PRODUCTION_JWT_SECRET_LEN = 32


class Settings(BaseSettings):
    """Typed runtime configuration for the CSP backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "CSP Emergency Response Platform"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    JWT_SECRET_KEY: str = DEFAULT_UNSAFE_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/csp_emergency"
    DATABASE_URL_SYNC: str = "postgresql+psycopg://postgres:postgres@localhost:5432/csp_emergency"

    HOSPITAL_ESCALATION_TIMEOUT_SECONDS: int = 60
    DEFAULT_CURRENCY: str = "INR"

    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_HOSPITAL_CHAT_ID: str = ""
    TELEGRAM_DRY_RUN: bool = True

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        """Reject unsafe DEBUG or JWT_SECRET_KEY values in production."""
        if self.ENVIRONMENT.strip().lower() == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be False when ENVIRONMENT=production.")
            secret = self.JWT_SECRET_KEY.strip()
            if (
                not secret
                or secret == DEFAULT_UNSAFE_JWT_SECRET
                or secret.startswith("CHANGE_ME")
                or len(secret) < MIN_PRODUCTION_JWT_SECRET_LEN
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be a non-default secret of at least "
                    f"{MIN_PRODUCTION_JWT_SECRET_LEN} characters when ENVIRONMENT=production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
