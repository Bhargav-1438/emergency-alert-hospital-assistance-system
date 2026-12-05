import { apiRequest } from "./client";
import type { AuthResponse, UserRole, UserSummary } from "../types/api";

export function loginUser(email: string, password: string): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function registerUser(payload: {
  email: string;
  password: string;
  full_name: string;
  phone: string;
  role: Extract<UserRole, "patient" | "driver">;
}): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchMe(): Promise<UserSummary> {
  return apiRequest<UserSummary>("/auth/me");
}
