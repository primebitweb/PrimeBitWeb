/** Public frontend configuration. NEXT_PUBLIC_* values are inlined at build time. */
const CONFIGURED = (process.env.NEXT_PUBLIC_API_URL ?? "").trim().replace(/\/$/, "");
const LOCAL_HOST = /^(localhost|127\.0\.0\.1|\[::1\])$/;

/**
 * Where the browser sends API calls. Empty (the default) = this same address: the web app forwards
 * /api/* to the backend (see next.config.ts), so the system works from a phone through Tailscale with
 * one address. An old .env.local that still says http://localhost:8000 is ignored on pages that were
 * not opened on this PC, because "localhost" on a phone is the phone itself.
 */
export function apiBase(): string {
  if (!CONFIGURED) return "";
  if (typeof window !== "undefined") {
    try {
      if (LOCAL_HOST.test(new URL(CONFIGURED).hostname) && !LOCAL_HOST.test(window.location.hostname)) return "";
    } catch {
      return "";
    }
  }
  return CONFIGURED;
}

/** For display: the configured address, or "" when calls go through this same address. */
export const API_URL = CONFIGURED;
export const API_PREFIX = "/api/v1";
