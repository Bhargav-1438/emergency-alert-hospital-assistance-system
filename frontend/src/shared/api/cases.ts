import { apiRequest } from "./client";
import type {
  CaseDetailResponse,
  CaseEventResponse,
  CaseExpenseResponse,
  ExpenseCategory,
} from "../types/api";

export function fetchCaseDetail(caseId: string): Promise<CaseDetailResponse> {
  return apiRequest<CaseDetailResponse>(`/cases/${caseId}`);
}

export function fetchCaseEvents(caseId: string): Promise<CaseEventResponse[]> {
  return apiRequest<CaseEventResponse[]>(`/cases/${caseId}/events`);
}

export function fetchCaseExpenses(caseId: string): Promise<CaseExpenseResponse[]> {
  return apiRequest<CaseExpenseResponse[]>(`/cases/${caseId}/expenses`);
}

export function createCaseExpense(
  caseId: string,
  payload: {
    category: ExpenseCategory;
    description: string;
    amount_cents: number;
    currency?: string;
  },
): Promise<CaseExpenseResponse> {
  return apiRequest<CaseExpenseResponse>(`/cases/${caseId}/expenses`, {
    method: "POST",
    body: JSON.stringify({ currency: "INR", ...payload }),
  });
}

export function cancelCaseAsFalseAlarm(caseId: string): Promise<CaseDetailResponse> {
  return apiRequest<CaseDetailResponse>(`/cases/${caseId}/cancel`, {
    method: "POST",
  });
}
