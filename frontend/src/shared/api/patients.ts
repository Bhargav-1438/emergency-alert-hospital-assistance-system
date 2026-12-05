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
