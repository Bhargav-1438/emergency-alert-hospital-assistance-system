"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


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

    JWT_SECRET_KEY: str = "DEV_ONLY_UNSAFE_CHANGE_ME_BEFORE_PRODUCTION"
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


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
