"use client";

import { useHealth } from "@/hooks/use-health";
import { API_URL } from "@/lib/config";

type Tone = "ok" | "warn" | "bad" | "idle";

const toneClass: Record<Tone, string> = {
  ok: "bg-emerald-500",
  warn: "bg-amber-500",
  bad: "bg-red-500",
  idle: "bg-zinc-400 animate-pulse",
};

function Row({ label, value, tone }: { label: string; value: string; tone?: Tone }) {
  return (
    <div className="flex items-center justify-between gap-4 border-t border-zinc-200 py-3 text-sm dark:border-zinc-800">
      <dt className="text-zinc-500 dark:text-zinc-400">{label}</dt>
      <dd className="flex items-center gap-2 font-medium" data-testid={`row-${label.toLowerCase().replace(/\s+/g, "-")}`}>
        {tone && <span className={`h-2 w-2 rounded-full ${toneClass[tone]}`} aria-hidden="true" />}
        {value}
      </dd>
    </div>
  );
}

export function BackendStatus() {
  const { state, check } = useHealth();

  const backend =
    state.kind === "loading"
      ? { text: "Checking…", tone: "idle" as Tone }
      : state.kind === "error"
        ? { text: "Not reachable", tone: "bad" as Tone }
        : { text: state.data.status === "ok" ? "Connected" : "Connected (degraded)", tone: (state.data.status === "ok" ? "ok" : "warn") as Tone };

  const database =
    state.kind === "ready"
      ? state.data.database.status === "ok"
        ? { text: "Connected", tone: "ok" as Tone }
        : { text: `Unavailable (${state.data.database.error ?? "unknown"})`, tone: "warn" as Tone }
      : { text: state.kind === "loading" ? "Checking…" : "Unknown", tone: "idle" as Tone };

  return (
    <section
      aria-labelledby="status-title"
      aria-busy={state.kind === "loading"}
      className="rounded-xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900"
    >
      <div className="mb-2 flex items-center justify-between gap-4">
        <h2 id="status-title" className="text-base font-semibold">
          System status
        </h2>
        <button
          type="button"
          onClick={() => void check()}
          disabled={state.kind === "loading"}
          className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
        >
          Check again
        </button>
      </div>

      <dl>
        <Row label="Backend API" value={backend.text} tone={backend.tone} />
        <Row label="Database" value={database.text} tone={database.tone} />
        {state.kind === "ready" && (
          <>
            <Row label="API version" value={state.data.version} />
            <Row label="Environment" value={state.data.environment} />
            <Row label="Response time" value={`${state.latencyMs} ms`} />
          </>
        )}
        <Row label="API address" value={API_URL} />
      </dl>

      {state.kind === "error" && (
        <p role="alert" className="mt-4 rounded-md bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">
          {state.message}
        </p>
      )}
      {state.kind === "ready" && state.data.database.status !== "ok" && (
        <p role="status" className="mt-4 rounded-md bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
          The API is running but cannot reach PostgreSQL. Check that PostgreSQL is running and the password in DATABASE_URL (root .env file) is correct.
        </p>
      )}
      {state.kind !== "loading" && (
        <p className="mt-4 text-xs text-zinc-500">Last checked {state.checkedAt.toLocaleTimeString()}</p>
      )}
    </section>
  );
}
