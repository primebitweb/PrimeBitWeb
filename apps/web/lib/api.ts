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

export class ApiError extends Error {
  constructor(message: string, public readonly status?: number) {
    super(message);
    this.name = "ApiError";
  }
}

/** GET a JSON endpoint of the PrimeBitWeb API, with a timeout. */
export async function apiGet<T>(path: string, timeoutMs = 6000): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_URL}${API_PREFIX}${path}`, {
      signal: controller.signal,
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const code = body?.detail?.code as string | undefined;
      throw new ApiError(code === "database_unavailable" ? "Database unavailable" : `API responded with ${res.status}`, res.status);
    }
    return (await res.json()) as T;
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

export const getHealth = () => apiGet<HealthResponse>("/health");
export const getSystemOverview = () => apiGet<SystemOverview>("/system/overview");
