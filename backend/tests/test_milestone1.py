"""Milestone 1 verification tests: config, security, 11-table schema, Guntur seed, and FastAPI app."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_device_api_key,
    hash_password,
    verify_device_api_key,
    verify_password,
)
from app.main import app
from app.models import Base
from app.seed.dev_seed import SIMULATED_GUNTUR_HOSPITALS


def test_settings_defaults():
    settings = get_settings()
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.DEFAULT_CURRENCY == "INR"
    assert settings.HOSPITAL_ESCALATION_TIMEOUT_SECONDS == 60


def test_password_hashing_and_verification():
    raw = "EmergencyTest!2026"
    hashed = hash_password(raw)
    assert hashed.startswith("scrypt$")
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_device_api_key_generation_and_verification():
    raw_key, key_hash = generate_device_api_key()
    assert raw_key.startswith("csp_dev_")
    assert verify_device_api_key(raw_key, key_hash) is True
    assert verify_device_api_key("csp_dev_invalid", key_hash) is False


def test_jwt_roundtrip():
    token = create_access_token("11111111-1111-1111-1111-111111111111", "patient")
    payload = decode_access_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["role"] == "patient"


def test_all_11_tables_registered_in_metadata():
    expected_tables = {
        "users",
        "patients",
        "emergency_contacts",
        "devices",
        "device_telemetry",
        "patient_locations",
        "hospitals",
        "ambulances",
        "cases",
        "case_events",
        "case_expenses",
    }
    assert set(Base.metadata.tables.keys()) == expected_tables


def test_guntur_seed_records_are_explicitly_simulated():
    assert len(SIMULATED_GUNTUR_HOSPITALS) == 3
    for h in SIMULATED_GUNTUR_HOSPITALS:
        assert "(Simulated)" in h["name"]
        assert 16.25 <= h["lat"] <= 16.35
        assert 80.38 <= h["lng"] <= 80.48
        assert "Guntur" in h["address"]


def test_health_endpoint_and_openapi():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["simulation_mode"] is True

    openapi_resp = client.get("/api/v1/openapi.json")
    assert openapi_resp.status_code == 200
    paths = openapi_resp.json()["paths"]
    assert "/api/v1/auth/register" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/auth/me" in paths
