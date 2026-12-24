import { API_PREFIX, API_URL } from "./config";

export type HealthResponse = {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: { status: "ok" | "unavailable"; error: string | null };
  time: string;
};

export type SystemOverview = {
  schema_revision: string | null;
  schema_head: string | null;
  schema_up_to_date: boolean;
  counts: Record<string, number>;
};

export type Me = {
  id: string;
  email: string;
  full_name: string;
  preferred_language: "ar" | "en";
  roles: string[];
  permissions: string[];
  session_expires_at: string;
};

export type AuditEntry = {
  id: string;
  occurred_at: string;
  actor_type: "user" | "agent" | "system";
  actor_label: string | null;
  action: string;
  entity_type: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  request_id: string | null;
};

export type AuditPage = { items: AuditEntry[]; next_cursor: string | null };

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
    public readonly code?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Call the PrimeBitWeb API. Sends the session cookie; times out; turns error bodies into ApiError. */
export async function apiFetch<T>(path: string, init: RequestInit = {}, timeoutMs = 8000): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_URL}${API_PREFIX}${path}`, {
      ...init,
      signal: controller.signal,
      credentials: "include",
      cache: "no-store",
      headers: { Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const detail = body?.detail;
      const code = typeof detail?.code === "string" ? detail.code : undefined;
      const message =
        typeof detail?.message === "string"
          ? detail.message
          : code === "database_unavailable"
            ? "Database unavailable"
            : `API responded with ${res.status}`;
      throw new ApiError(message, res.status, code);
    }
    return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(`No response from the API within ${timeoutMs / 1000}s`);
    }
    throw new ApiError(`Cannot reach the API at ${API_URL}. Is the backend running?`);
  } finally {
    clearTimeout(timer);
  }
}

export const apiGet = <T>(path: string) => apiFetch<T>(path);
export const apiPost = <T>(path: string, body?: unknown) =>
  apiFetch<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const getHealth = () => apiGet<HealthResponse>("/health");
export const getSystemOverview = () => apiGet<SystemOverview>("/system/overview");
export const getMe = () => apiGet<Me>("/auth/me");
export const login = (email: string, password: string) => apiPost<Me>("/auth/login", { email, password });
export const logout = () => apiPost<void>("/auth/logout");
export const getRecentAudit = () => apiGet<AuditPage>("/audit-logs?limit=15");

export const isUnauthenticated = (err: unknown) => err instanceof ApiError && err.status === 401;
