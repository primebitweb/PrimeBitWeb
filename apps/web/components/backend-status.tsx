"use client";

import { Card } from "@/components/ui";
import { useHealth } from "@/hooks/use-health";
import { API_URL } from "@/lib/config";
import { usePrefs } from "@/lib/prefs";

type Tone = "ok" | "warn" | "bad" | "idle";
const toneClass: Record<Tone, string> = { ok: "bg-accent", warn: "bg-warn", bad: "bg-danger", idle: "bg-muted animate-pulse" };

export function Row({ label, value, tone, testId }: { label: string; value: string; tone?: Tone; testId?: string }) {
  return (
    <div className="flex items-center justify-between gap-4 border-t border-border py-3 text-sm">
      <dt className="text-muted">{label}</dt>
      <dd className="flex items-center gap-2 font-semibold" data-testid={testId}>
        {tone && <span className={`h-2 w-2 rounded-full ${toneClass[tone]}`} aria-hidden="true" />}
        {value}
      </dd>
    </div>
  );
}

export function BackendStatus() {
  const { t } = usePrefs();
  const { state, check } = useHealth();
  const backend =
    state.kind === "loading"
      ? { text: t("checking"), tone: "idle" as Tone }
      : state.kind === "error"
        ? { text: t("notReachable"), tone: "bad" as Tone }
        : { text: state.data.status === "ok" ? t("connected") : t("connectedDegraded"), tone: (state.data.status === "ok" ? "ok" : "warn") as Tone };
  const database =
    state.kind === "ready"
      ? state.data.database.status === "ok"
        ? { text: t("connected"), tone: "ok" as Tone }
        : { text: `${t("unavailable")} (${state.data.database.error ?? "?"})`, tone: "warn" as Tone }
      : { text: state.kind === "loading" ? t("checking") : t("unknown"), tone: "idle" as Tone };

  return (
    <Card
      title={t("statusTitle")}
      id="status-title"
      action={
        <button type="button" onClick={() => void check()} disabled={state.kind === "loading"} className="h-8 rounded-md border border-border px-3 text-sm font-semibold hover:bg-surface-2 disabled:opacity-50">
          {t("checkAgain")}
        </button>
      }
    >
      <dl aria-busy={state.kind === "loading"}>
        <Row label={t("backendApi")} value={backend.text} tone={backend.tone} testId="row-backend-api" />
        <Row label={t("database")} value={database.text} tone={database.tone} testId="row-database" />
        {state.kind === "ready" && (
          <>
            <Row label={t("apiVersion")} value={state.data.version} />
            <Row label={t("environment")} value={state.data.environment} />
            <Row label={t("responseTime")} value={`${state.latencyMs} ms`} />
          </>
        )}
        <Row label={t("apiAddress")} value={API_URL || t("apiSameAddress")} />
      </dl>
      {state.kind === "error" && (
        <p role="alert" className="mt-3 rounded-md bg-danger-soft p-3 text-sm text-danger">
          {t("errApiDown")}
        </p>
      )}
      {state.kind === "ready" && state.data.database.status !== "ok" && (
        <p role="status" className="mt-3 rounded-md bg-warn-soft p-3 text-sm text-warn">
          {t("dbDownHint")}
        </p>
      )}
      {state.kind !== "loading" && <p className="mt-3 text-xs text-muted">{t("lastChecked", { t: state.checkedAt.toLocaleTimeString() })}</p>}
    </Card>
  );
}
