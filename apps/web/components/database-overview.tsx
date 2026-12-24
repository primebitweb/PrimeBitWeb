"use client";

import { useApi } from "@/hooks/use-api";
import { getSystemOverview } from "@/lib/api";

const LABELS: Record<string, string> = {
  departments: "Departments",
  agents: "AI employees",
  users: "Users",
  roles: "Roles",
  permissions: "Permissions",
  audit_logs: "Audit log entries",
  notifications: "Notifications",
};

export function DatabaseOverview() {
  const { state, reload } = useApi(getSystemOverview);

  return (
    <section
      aria-labelledby="db-title"
      aria-busy={state.kind === "loading"}
      className="rounded-xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900"
    >
      <div className="mb-2 flex items-center justify-between gap-4">
        <h2 id="db-title" className="text-base font-semibold">
          Database contents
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

      {state.kind === "error" && state.status === 401 && (
        <p className="mt-2 text-sm text-zinc-500">Sign in to see the database contents.</p>
      )}
      {state.kind === "error" && state.status !== 401 && (
        <p role="alert" className="mt-2 rounded-md bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
          {state.message}. Check that PostgreSQL is running and run <code className="font-mono">scripts\db-init.ps1</code> (see docs/setup.md).
        </p>
      )}

      {state.kind === "ready" && (
        <>
          <dl>
            <div className="flex items-center justify-between gap-4 border-t border-zinc-200 py-3 text-sm dark:border-zinc-800">
              <dt className="text-zinc-500 dark:text-zinc-400">Schema version</dt>
              <dd className="flex items-center gap-2 font-medium" data-testid="row-schema">
                <span
                  className={`h-2 w-2 rounded-full ${state.data.schema_up_to_date ? "bg-emerald-500" : "bg-amber-500"}`}
                  aria-hidden="true"
                />
                {state.data.schema_revision
                  ? `${state.data.schema_revision}${state.data.schema_up_to_date ? " (up to date)" : ` (latest is ${state.data.schema_head})`}`
                  : "Not created yet"}
              </dd>
            </div>
            {Object.entries(state.data.counts).map(([key, value]) => (
              <div key={key} className="flex items-center justify-between gap-4 border-t border-zinc-200 py-3 text-sm dark:border-zinc-800">
                <dt className="text-zinc-500 dark:text-zinc-400">{LABELS[key] ?? key}</dt>
                <dd className="font-medium tabular-nums" data-testid={`count-${key}`}>
                  {value}
                </dd>
              </div>
            ))}
          </dl>
          {!state.data.schema_up_to_date && (
            <p role="status" className="mt-4 rounded-md bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
              The database is not up to date. Run <code className="font-mono">scripts\db-init.ps1</code>.
            </p>
          )}
        </>
      )}
    </section>
  );
}
