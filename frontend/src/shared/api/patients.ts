import { apiRequest } from "./client";
import type {
  AlertAckResponse,
  CaseDetailResponse,
  DeviceRegisterResponse,
  DeviceSummaryResponse,
  EmergencyContactResponse,
  PatientLocationResponse,
  PatientProfileResponse,
  PatientProfileUpdateRequest,
} from "../types/api";

export function fetchPatientProfile(): Promise<PatientProfileResponse> {
  return apiRequest<PatientProfileResponse>("/patients/me");
}

export function updatePatientProfile(
  payload: PatientProfileUpdateRequest,
): Promise<PatientProfileResponse> {
  return apiRequest<PatientProfileResponse>("/patients/me", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function fetchPatientContacts(): Promise<EmergencyContactResponse[]> {
  return apiRequest<EmergencyContactResponse[]>("/patients/me/contacts");
}

export function createPatientContact(payload: {
  name: string;
  relationship: string;
  phone: string;
  telegram_chat_id?: string | null;
  priority_order: number;
}): Promise<EmergencyContactResponse> {
  return apiRequest<EmergencyContactResponse>("/patients/me/contacts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deletePatientContact(contactId: string): Promise<void> {
  return apiRequest<void>(`/patients/me/contacts/${contactId}`, {
    method: "DELETE",
  });
}

export function reportPatientLocation(payload: {
  lat: number;
  lng: number;
  accuracy_m?: number | null;
}): Promise<PatientLocationResponse> {
  return apiRequest<PatientLocationResponse>("/patients/me/location", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchPatientCases(): Promise<CaseDetailResponse[]> {
  return apiRequest<CaseDetailResponse[]>("/patients/me/cases");
}

export function submitManualSos(payload: {
  event_id: string;
  lat?: number | null;
  lng?: number | null;
  notes?: string | null;
}): Promise<AlertAckResponse> {
  return apiRequest<AlertAckResponse>("/alerts/sos", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchMyDevices(): Promise<DeviceSummaryResponse[]> {
  return apiRequest<DeviceSummaryResponse[]>("/devices/me");
}

export function registerPatientDevice(payload: {
  device_uid: string;
  firmware_version?: string;
}): Promise<DeviceRegisterResponse> {
  return apiRequest<DeviceRegisterResponse>("/devices/register", {
    method: "POST",
    body: JSON.stringify({ firmware_version: "sim-0.1", ...payload }),
  });
}

export function simulateDeviceTelemetry(
  deviceUid: string,
  payload: {
    recorded_at: string;
    accel_magnitude_g: number | null;
    is_immobile: boolean;
    heart_rate_bpm: number | null;
    spo2_pct: number | null;
    vitals_is_simulated: boolean;
    gps_lat?: number | null;
    gps_lng?: number | null;
    battery_pct?: number | null;
  },
): Promise<{ status: string; device_uid: string; vitals_is_simulated: boolean }> {
  return apiRequest(`/devices/${encodeURIComponent(deviceUid)}/simulate-telemetry`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function simulateDeviceAlert(
  deviceUid: string,
  payload: {
    event_id: string;
    triggered_at: string;
    impact_g: number;
    immobility_seconds: number;
    heart_rate_bpm: number | null;
    spo2_pct: number | null;
    gps_lat?: number | null;
    gps_lng?: number | null;
  },
): Promise<AlertAckResponse> {
  return apiRequest<AlertAckResponse>(`/devices/${encodeURIComponent(deviceUid)}/simulate-alert`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
