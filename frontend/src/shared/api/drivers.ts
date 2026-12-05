import { apiRequest } from "./client";
import type {
  AmbulanceStatus,
  CaseStatus,
  DriverAssignmentResponse,
  DriverAvailabilityResponse,
  DriverCaseStatusResponse,
  DriverLocationUpdateResponse,
} from "../types/api";

export function fetchDriverAssignment(): Promise<DriverAssignmentResponse> {
  return apiRequest<DriverAssignmentResponse>("/drivers/me/assignment");
}

export function updateDriverLocation(payload: {
  lat: number;
  lng: number;
  heading_deg?: number | null;
  speed_kmh?: number | null;
  is_simulated: boolean;
}): Promise<DriverLocationUpdateResponse> {
  return apiRequest<DriverLocationUpdateResponse>("/drivers/me/location", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateDriverCaseStatus(
  caseId: string,
  status: Extract<CaseStatus, "EN_ROUTE" | "ARRIVED" | "AT_HOSPITAL">,
): Promise<DriverCaseStatusResponse> {
  return apiRequest<DriverCaseStatusResponse>(`/drivers/me/cases/${caseId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

export function updateDriverAvailability(
  status: Extract<AmbulanceStatus, "AVAILABLE" | "OFFLINE">,
): Promise<DriverAvailabilityResponse> {
  return apiRequest<DriverAvailabilityResponse>("/drivers/me/status", {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}
