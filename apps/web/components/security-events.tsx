"use client";

import { useApi } from "@/hooks/use-api";
import { getRecentAudit } from "@/lib/api";

const LABELS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.logout": "Signed out",
  "auth.login_failed": "Failed sign-in",
  "auth.account_locked": "Account locked",
  "auth.permission_denied": "Access denied",
  "user.created": "User created",
  "user.password_changed": "Password changed",
  "database.seed": "Database seeded",
};

export function SecurityEvents() {
  const { state, reload } = useApi(getRecentAudit);

  return (
    <section
      aria-labelledby="audit-title"
      aria-busy={state.kind === "loading"}
      className="rounded-xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900"
    >
      <div className="mb-2 flex items-center justify-between gap-4">
        <h2 id="audit-title" className="text-base font-semibold">
          Recent security events
        </h2>
        <button
          type="button"
          onClick={() => void reload()}
          disabled={state.kind === "loading"}
          className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
        >
          Refresh
        </button>
      </div>
      {state.kind === "loading" && <p className="py-3 text-sm text-zinc-500">Loading…</p>}
      {state.kind === "error" && (
        <p role="alert" className="mt-2 rounded-md bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
          {state.status === 403 ? "Your role cannot view the audit log." : state.message}
        </p>
      )}
      {state.kind === "ready" && (
        <ul className="divide-y divide-zinc-200 text-sm dark:divide-zinc-800" data-testid="audit-list">
          {state.data.items.map((e) => (
            <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2.5">
              <span className="font-medium">
                {LABELS[e.action] ?? e.action}
                {typeof e.details.reason === "string" && <span className="font-normal text-zinc-500"> · {e.details.reason.replaceAll("_", " ")}</span>}
              </span>
              <span className="text-zinc-500">
                {e.actor_label ?? e.actor_type}
                {e.ip_address && ` · ${e.ip_address}`} · {new Date(e.occurred_at).toLocaleString()}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
