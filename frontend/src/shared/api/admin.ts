import { apiRequest } from "./client";
import type {
  AdminAmbulanceSummary,
  AdminHospitalSummary,
  CaseDetailResponse,
} from "../types/api";

export function fetchAdminCases(): Promise<CaseDetailResponse[]> {
  return apiRequest<CaseDetailResponse[]>("/admin/cases");
}

export function fetchAdminHospitals(): Promise<AdminHospitalSummary[]> {
  return apiRequest<AdminHospitalSummary[]>("/admin/hospitals");
}

export function fetchAdminAmbulances(): Promise<AdminAmbulanceSummary[]> {
  return apiRequest<AdminAmbulanceSummary[]>("/admin/ambulances");
}
