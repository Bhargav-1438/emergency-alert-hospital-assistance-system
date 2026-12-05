export type UserRole = "patient" | "hospital" | "driver" | "admin";

export type CaseStatus =
  | "ALERT_RECEIVED"
  | "HOSPITAL_NOTIFIED"
  | "HOSPITAL_ACCEPTED"
  | "AMBULANCE_ASSIGNED"
  | "EN_ROUTE"
  | "ARRIVED"
  | "AT_HOSPITAL"
  | "CLOSED"
  | "FALSE_ALARM";

export type AmbulanceStatus =
  | "AVAILABLE"
  | "DISPATCHED"
  | "EN_ROUTE"
  | "ARRIVED"
  | "AT_HOSPITAL"
  | "OFFLINE";

export type TriggerType = "WRISTBAND_IMPACT" | "MANUAL_SOS";
export type LocationSource = "WRISTBAND_GPS" | "PWA_LAST_KNOWN" | "HOME_ADDRESS";
export type ExpenseCategory =
  | "AMBULANCE"
  | "EMERGENCY_TRIAGE"
  | "MEDICATION"
  | "DIAGNOSTICS"
  | "OTHER";

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  phone: string;
  role: UserRole;
  hospital_id: string | null;
  patient_id: string | null;
  ambulance_id: string | null;
}

export interface AuthResponse {
  user: UserSummary;
  access_token: string;
  token_type: string;
}

export interface VitalsSnapshot {
  heart_rate_bpm: number | null;
  spo2_pct: number | null;
  is_simulated: boolean;
}

export interface PatientTriageSummary {
  id: string;
  full_name: string;
  phone: string;
  blood_group: string | null;
  allergies: string | null;
  medical_conditions: string | null;
}

export interface AmbulanceDispatchSummary {
  id: string;
  vehicle_number: string;
  status: AmbulanceStatus;
  is_simulated: boolean;
}

export interface HospitalAlertSummary {
  case_id: string;
  case_code: string;
  status: CaseStatus;
  trigger_type: TriggerType;
  location_source: LocationSource;
  incident_lat: number;
  incident_lng: number;
  hospital_notified_at: string | null;
  escalation_count: number;
  notes: string | null;
  patient: PatientTriageSummary;
  vitals: VitalsSnapshot | null;
  hospital_is_simulated: boolean;
}

export interface HospitalAcceptResponse {
  case_id: string;
  case_code: string;
  status: CaseStatus;
  ambulance: AmbulanceDispatchSummary | null;
  dispatch_warning: string | null;
  estimated_arrival_at: string | null;
}

export interface HospitalDeclineResponse {
  case_id: string;
  case_code: string;
  status: CaseStatus;
  escalated_to_hospital_id: string | null;
  escalated_to_hospital_name: string | null;
}

export interface CaseHospitalSummary {
  id: string;
  name: string;
  address: string;
  phone: string;
  lat: number;
  lng: number;
  is_simulated: boolean;
}

export interface CaseAmbulanceSummary {
  id: string;
  vehicle_number: string;
  status: AmbulanceStatus;
  current_lat: number | null;
  current_lng: number | null;
  last_location_at: string | null;
  is_simulated: boolean;
}

export interface CaseDetailResponse {
  id: string;
  case_code: string;
  status: CaseStatus;
  trigger_type: TriggerType;
  location_source: LocationSource;
  incident_lat: number;
  incident_lng: number;
  hospital: CaseHospitalSummary | null;
  ambulance: CaseAmbulanceSummary | null;
  estimated_arrival_at: string | null;
  escalation_count: number;
  notes: string | null;
  created_at: string;
  closed_at: string | null;
}

export interface CaseEventResponse {
  id: number;
  case_id: string;
  from_status: string | null;
  to_status: string;
  actor_type: string;
  actor_id: string | null;
  message: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface CaseExpenseResponse {
  id: string;
  case_id: string;
  recorded_by_user_id: string;
  category: ExpenseCategory;
  description: string;
  amount_cents: number;
  currency: string;
  created_at: string;
}

export interface WsEnvelope {
  event: string;
  timestamp?: string;
  case_id?: string | null;
  data?: Record<string, unknown>;
}

export interface GeoPointOut {
  lat: number;
  lng: number;
  is_simulated: boolean;
}

export interface RouteInfoOut {
  distance_meters: number;
  duration_seconds: number;
  eta_at: string;
  geometry_geojson: { type: string; coordinates: number[][] };
  route_source: string;
  is_simulated_eta: boolean;
}

export interface DriverAssignmentResponse {
  has_assignment: boolean;
  ambulance_id: string;
  vehicle_number: string;
  ambulance_status: AmbulanceStatus;
  ambulance_is_simulated: boolean;
  case_id: string | null;
  case_code: string | null;
  case_status: CaseStatus | null;
  pickup: GeoPointOut | null;
  hospital_name: string | null;
  hospital_location: GeoPointOut | null;
  route: RouteInfoOut | null;
}

export interface DriverLocationUpdateResponse {
  ambulance_id: string;
  lat: number;
  lng: number;
  is_simulated: boolean;
  estimated_arrival_at: string | null;
  route_source: string | null;
  is_simulated_eta: boolean | null;
}

export interface DriverCaseStatusResponse {
  case_id: string;
  case_code: string;
  status: CaseStatus;
  ambulance_status: AmbulanceStatus;
}

export interface DriverAvailabilityResponse {
  ambulance_id: string;
  vehicle_number: string;
  status: AmbulanceStatus;
}

export interface PatientProfileResponse {
  id: string;
  user_id: string;
  full_name: string;
  email: string;
  phone: string;
  date_of_birth: string | null;
  blood_group: string | null;
  allergies: string | null;
  medical_conditions: string | null;
  home_address: string | null;
  home_lat: number | null;
  home_lng: number | null;
}

export interface PatientProfileUpdateRequest {
  date_of_birth?: string | null;
  blood_group?: string | null;
  allergies?: string | null;
  medical_conditions?: string | null;
  home_address?: string | null;
  home_lat?: number | null;
  home_lng?: number | null;
}

export interface EmergencyContactResponse {
  id: string;
  patient_id: string;
  name: string;
  relationship: string;
  phone: string;
  telegram_chat_id: string | null;
  priority_order: number;
}

export interface PatientLocationResponse {
  id: number;
  recorded_at: string;
}

export interface AlertAckResponse {
  ack_status: string;
  deduplicated: boolean;
  case_id: string;
  case_code: string;
  case_status: CaseStatus;
  location_source: LocationSource;
  trigger_type: TriggerType;
}

export interface DeviceSummaryResponse {
  id: string;
  device_uid: string;
  firmware_version: string;
  battery_pct: number | null;
  last_seen_at: string | null;
  is_active: boolean;
}

export interface DeviceRegisterResponse {
  device_id: string;
  device_uid: string;
  device_api_key: string;
  firmware_version: string;
}

export interface AdminHospitalSummary {
  id: string;
  name: string;
  address: string;
  phone: string;
  lat: number;
  lng: number;
  is_accepting_cases: boolean;
  available_er_beds: number;
  is_simulated: boolean;
}

export interface AdminAmbulanceSummary {
  id: string;
  hospital_id: string | null;
  driver_user_id: string | null;
  vehicle_number: string;
  status: AmbulanceStatus;
  current_lat: number | null;
  current_lng: number | null;
  last_location_at: string | null;
  is_simulated: boolean;
}
