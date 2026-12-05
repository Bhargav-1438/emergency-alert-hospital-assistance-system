"""Domain enums shared across ORM models and Pydantic schemas."""

from enum import Enum


class UserRole(str, Enum):
    PATIENT = "patient"
    HOSPITAL = "hospital"
    DRIVER = "driver"
    ADMIN = "admin"


class AmbulanceStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    DISPATCHED = "DISPATCHED"
    EN_ROUTE = "EN_ROUTE"
    ARRIVED = "ARRIVED"
    AT_HOSPITAL = "AT_HOSPITAL"
    OFFLINE = "OFFLINE"


class TriggerType(str, Enum):
    WRISTBAND_IMPACT = "WRISTBAND_IMPACT"
    MANUAL_SOS = "MANUAL_SOS"


class CaseStatus(str, Enum):
    ALERT_RECEIVED = "ALERT_RECEIVED"
    HOSPITAL_NOTIFIED = "HOSPITAL_NOTIFIED"
    HOSPITAL_ACCEPTED = "HOSPITAL_ACCEPTED"
    AMBULANCE_ASSIGNED = "AMBULANCE_ASSIGNED"
    EN_ROUTE = "EN_ROUTE"
    ARRIVED = "ARRIVED"
    AT_HOSPITAL = "AT_HOSPITAL"
    CLOSED = "CLOSED"
    FALSE_ALARM = "FALSE_ALARM"


class LocationSource(str, Enum):
    WRISTBAND_GPS = "WRISTBAND_GPS"
    PWA_LAST_KNOWN = "PWA_LAST_KNOWN"
    HOME_ADDRESS = "HOME_ADDRESS"


class ActorType(str, Enum):
    DEVICE = "DEVICE"
    PATIENT = "PATIENT"
    HOSPITAL = "HOSPITAL"
    DRIVER = "DRIVER"
    DISPATCH_ENGINE = "DISPATCH_ENGINE"
    SYSTEM_WATCHDOG = "SYSTEM_WATCHDOG"
    ADMIN = "ADMIN"


class ExpenseCategory(str, Enum):
    AMBULANCE = "AMBULANCE"
    EMERGENCY_TRIAGE = "EMERGENCY_TRIAGE"
    MEDICATION = "MEDICATION"
    DIAGNOSTICS = "DIAGNOSTICS"
    OTHER = "OTHER"
