import type {
  ChatResponse,
  Employee,
  GoogleSheetsStatus,
  KnowledgePage,
  KnowledgeScanResponse,
  KnowledgeStatus,
  RoutingRule,
} from "../types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function buildBasicAuthHeader(username: string, password: string): string {
  const bytes = new TextEncoder().encode(`${username}:${password}`);
  let binary = "";
  for (const b of bytes) {
    binary += String.fromCharCode(b);
  }
  return `Basic ${btoa(binary)}`;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  authHeader?: string
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (authHeader) {
    headers.set("Authorization", authHeader);
  }

  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export function sendChatMessage(payload: {
  conversation_id: string | null;
  message: string;
  client_message_id: string;
}): Promise<ChatResponse> {
  return request<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getKnowledgeStatus(auth: string): Promise<KnowledgeStatus> {
  return request<KnowledgeStatus>("/api/knowledge/status", {}, auth);
}

export function scanKnowledgeSections(
  auth: string,
  websiteUrl?: string
): Promise<KnowledgeScanResponse> {
  return request<KnowledgeScanResponse>(
    "/api/knowledge/scan",
    {
      method: "POST",
      body: JSON.stringify(websiteUrl ? { website_url: websiteUrl } : {}),
    },
    auth
  );
}

export function syncKnowledgeBase(
  auth: string,
  payload: {
    website_url?: string;
    allowed_sections?: string[];
    target_urls?: string[];
  }
): Promise<KnowledgeStatus> {
  return request<KnowledgeStatus>(
    "/api/knowledge/sync",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    auth
  );
}

export function listEmployees(auth: string): Promise<Employee[]> {
  return request<Employee[]>("/api/employees", {}, auth);
}

export function createEmployee(
  auth: string,
  payload: { name: string; email: string | null; department: string }
): Promise<Employee> {
  return request<Employee>(
    "/api/employees",
    { method: "POST", body: JSON.stringify(payload) },
    auth
  );
}

export function updateEmployee(
  auth: string,
  id: number,
  payload: { name?: string; email?: string | null; department?: string; is_active?: boolean }
): Promise<Employee> {
  return request<Employee>(
    `/api/employees/${id}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    auth
  );
}

export function deactivateEmployee(auth: string, id: number): Promise<Employee> {
  return request<Employee>(`/api/employees/${id}`, { method: "DELETE" }, auth);
}

export function listRoutingRules(auth: string): Promise<RoutingRule[]> {
  return request<RoutingRule[]>("/api/routing-rules", {}, auth);
}

export function updateRoutingRule(
  auth: string,
  category: string,
  employeeId: number
): Promise<RoutingRule> {
  return request<RoutingRule>(
    `/api/routing-rules/${encodeURIComponent(category)}`,
    { method: "PUT", body: JSON.stringify({ employee_id: employeeId }) },
    auth
  );
}

export function getGoogleSheetsStatus(auth: string): Promise<GoogleSheetsStatus> {
  return request<GoogleSheetsStatus>("/api/integrations/google-sheets/status", {}, auth);
}

export function getScrapedPages(auth: string) {
  return request<KnowledgePage[]>("/api/knowledge/pages", {}, auth);
}
