"""Async SQLAlchemy engine, session factory, and declarative base."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def _create_engine():
    settings = get_settings()
    connect_args: dict[str, object] = {}
    if "asyncpg" in settings.DATABASE_URL:
        connect_args["server_settings"] = {"search_path": "public,extensions"}
        if ":6543/" in settings.DATABASE_URL:
            connect_args["statement_cache_size"] = 0
    return create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG and settings.ENVIRONMENT.strip().lower() != "production",
        pool_pre_ping=True,
        connect_args=connect_args,
    )


engine = _create_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    async with AsyncSessionLocal() as session:
        yield session
