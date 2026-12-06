"""Focused tests for P0-3 production configuration startup validation."""

import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_UNSAFE_JWT_SECRET, Settings


def test_production_rejects_default_jwt_secret():
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DEBUG=False,
            JWT_SECRET_KEY=DEFAULT_UNSAFE_JWT_SECRET,
        )


def test_production_rejects_short_jwt_secret():
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DEBUG=False,
            JWT_SECRET_KEY="too_short_secret_123",
        )


def test_production_rejects_debug_true():
    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DEBUG=True,
            JWT_SECRET_KEY="A" * 40,
        )


def test_production_accepts_strong_secret_and_debug_false():
    cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DEBUG=False,
        JWT_SECRET_KEY="X" * 40,
    )
    assert cfg.ENVIRONMENT == "production"
    assert cfg.DEBUG is False


def test_development_defaults_remain_accepted():
    cfg = Settings(_env_file=None)
    assert cfg.ENVIRONMENT == "development"
    assert cfg.DEBUG is True
    assert cfg.JWT_SECRET_KEY == DEFAULT_UNSAFE_JWT_SECRET
