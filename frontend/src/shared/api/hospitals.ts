import { apiRequest } from "./client";
import type {
  CaseStatus,
  HospitalAcceptResponse,
  HospitalAlertSummary,
  HospitalDeclineResponse,
} from "../types/api";

export function fetchHospitalAlerts(statuses?: CaseStatus[]): Promise<HospitalAlertSummary[]> {
  const query = statuses && statuses.length > 0 ? `?status=${statuses.join(",")}` : "";
  return apiRequest<HospitalAlertSummary[]>(`/hospitals/me/alerts${query}`);
}

export function acceptHospitalCase(caseId: string): Promise<HospitalAcceptResponse> {
  return apiRequest<HospitalAcceptResponse>(`/hospitals/cases/${caseId}/accept`, {
    method: "POST",
  });
}

export function declineHospitalCase(
  caseId: string,
  reason: string,
): Promise<HospitalDeclineResponse> {
  return apiRequest<HospitalDeclineResponse>(`/hospitals/cases/${caseId}/decline`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function updateHospitalCaseStatus(
  caseId: string,
  status: Extract<CaseStatus, "CLOSED" | "FALSE_ALARM">,
  notes?: string,
): Promise<HospitalAcceptResponse> {
  return apiRequest<HospitalAcceptResponse>(`/hospitals/cases/${caseId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status, notes }),
  });
}
