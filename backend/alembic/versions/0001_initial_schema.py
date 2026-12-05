"""Initial CSP 11-table PostGIS schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-03
"""

from typing import Sequence, Union

from alembic import op
import geoalchemy2
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS extensions;")
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;")
    op.execute("SET search_path TO public, extensions;")

    user_role = postgresql.ENUM("patient", "hospital", "driver", "admin", name="user_role")
    ambulance_status = postgresql.ENUM(
        "AVAILABLE", "DISPATCHED", "EN_ROUTE", "ARRIVED", "AT_HOSPITAL", "OFFLINE",
        name="ambulance_status",
    )
    trigger_type = postgresql.ENUM("WRISTBAND_IMPACT", "MANUAL_SOS", name="trigger_type")
    case_status = postgresql.ENUM(
        "ALERT_RECEIVED",
        "HOSPITAL_NOTIFIED",
        "HOSPITAL_ACCEPTED",
        "AMBULANCE_ASSIGNED",
        "EN_ROUTE",
        "ARRIVED",
        "AT_HOSPITAL",
        "CLOSED",
        "FALSE_ALARM",
        name="case_status",
    )
    location_source = postgresql.ENUM(
        "WRISTBAND_GPS", "PWA_LAST_KNOWN", "HOME_ADDRESS", name="location_source"
    )
    actor_type = postgresql.ENUM(
        "DEVICE",
        "PATIENT",
        "HOSPITAL",
        "DRIVER",
        "DISPATCH_ENGINE",
        "SYSTEM_WATCHDOG",
        "ADMIN",
        name="actor_type",
    )
    expense_category = postgresql.ENUM(
        "AMBULANCE", "EMERGENCY_TRIAGE", "MEDICATION", "DIAGNOSTICS", "OTHER",
        name="expense_category",
    )

    op.create_table(
        "hospitals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("is_accepting_cases", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("available_er_beds", sa.Integer(), nullable=False, server_default=sa.text("5")),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index("ix_hospitals_location_gist", "hospitals", ["location"], postgresql_using="gist")

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("role", user_role, nullable=False),
        sa.Column("hospital_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "patients",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("blood_group", sa.String(10), nullable=True),
        sa.Column("allergies", sa.Text(), nullable=True),
        sa.Column("medical_conditions", sa.Text(), nullable=True),
        sa.Column("home_address", sa.Text(), nullable=True),
        sa.Column("home_location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_patients_home_location_gist", "patients", ["home_location"], postgresql_using="gist")

    op.create_table(
        "emergency_contacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("relationship", sa.String(60), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("telegram_chat_id", sa.String(64), nullable=True),
        sa.Column("priority_order", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )

    op.create_table(
        "devices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("device_uid", sa.String(64), nullable=False, unique=True),
        sa.Column("api_key_hash", sa.String(255), nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="SET NULL"), nullable=True),
        sa.Column("firmware_version", sa.String(32), nullable=False, server_default=sa.text("'sim-0.1'")),
        sa.Column("battery_pct", sa.Integer(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )

    op.create_table(
        "device_telemetry",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("accel_magnitude_g", sa.Float(), nullable=True),
        sa.Column("is_immobile", sa.Boolean(), nullable=True),
        sa.Column("heart_rate_bpm", sa.Integer(), nullable=True),
        sa.Column("spo2_pct", sa.Float(), nullable=True),
        sa.Column("vitals_is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=True),
        sa.Column("battery_pct", sa.Integer(), nullable=True),
    )
    op.create_index("ix_device_telemetry_device_recorded", "device_telemetry", ["device_id", "recorded_at"])

    op.create_table(
        "patient_locations",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_patient_locations_patient_recorded", "patient_locations", ["patient_id", "recorded_at"])

    op.create_table(
        "ambulances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("hospital_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("driver_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True),
        sa.Column("vehicle_number", sa.String(40), nullable=False, unique=True),
        sa.Column("status", ambulance_status, nullable=False, server_default=sa.text("'AVAILABLE'")),
        sa.Column("current_location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=True),
        sa.Column("last_location_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index("ix_ambulances_location_gist", "ambulances", ["current_location"], postgresql_using="gist")

    op.create_table(
        "cases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("case_code", sa.String(24), nullable=False, unique=True),
        sa.Column("source_event_id", sa.String(128), nullable=False, unique=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("trigger_type", trigger_type, nullable=False),
        sa.Column("status", case_status, nullable=False),
        sa.Column("incident_location", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False),
        sa.Column("location_source", location_source, nullable=False),
        sa.Column("hospital_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ambulance_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("ambulances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("hospital_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalation_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("rejected_hospital_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("estimated_arrival_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_cases_incident_location_gist", "cases", ["incident_location"], postgresql_using="gist")
    op.create_index(
        "ix_cases_watchdog_notified",
        "cases",
        ["status", "hospital_notified_at"],
        postgresql_where=sa.text("status = 'HOSPITAL_NOTIFIED'"),
    )

    op.create_table(
        "case_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("actor_type", actor_type, nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "case_expenses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recorded_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("category", expense_category, nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default=sa.text("'INR'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount_cents >= 0", name="ck_case_expenses_amount_non_negative"),
    )


def downgrade() -> None:
    op.drop_table("case_expenses")
    op.drop_table("case_events")
    op.drop_index("ix_cases_watchdog_notified", table_name="cases")
    op.drop_index("ix_cases_incident_location_gist", table_name="cases")
    op.drop_table("cases")
    op.drop_index("ix_ambulances_location_gist", table_name="ambulances")
    op.drop_table("ambulances")
    op.drop_index("ix_patient_locations_patient_recorded", table_name="patient_locations")
    op.drop_table("patient_locations")
    op.drop_index("ix_device_telemetry_device_recorded", table_name="device_telemetry")
    op.drop_table("device_telemetry")
    op.drop_table("devices")
    op.drop_table("emergency_contacts")
    op.drop_index("ix_patients_home_location_gist", table_name="patients")
    op.drop_table("patients")
    op.drop_table("users")
    op.drop_index("ix_hospitals_location_gist", table_name="hospitals")
    op.drop_table("hospitals")

    for enum_name in (
        "expense_category",
        "actor_type",
        "location_source",
        "case_status",
        "trigger_type",
        "ambulance_status",
        "user_role",
    ):
        op.execute(f"DROP TYPE IF EXISTS {enum_name};")
