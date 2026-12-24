"use client";

import { Row } from "@/components/backend-status";
import { Card, ErrorBox, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { getSystemOverview } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

export function DatabaseOverview() {
  const { t, td, lang } = usePrefs();
  const { state, reload } = useApi(getSystemOverview);
  const errorMessage = useErrorMessage();

  return (
    <Card
      title={t("dbContents")}
      id="db-title"
      action={
        <button type="button" onClick={() => void reload()} disabled={state.kind === "loading"} className="h-8 rounded-md border border-border px-3 text-sm font-semibold hover:bg-surface-2 disabled:opacity-50">
          {t("refresh")}
        </button>
      }
    >
      {state.kind === "loading" && <Skeleton className="h-32 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && (
        <>
          <dl>
            <Row
              label={t("schemaVersion")}
              testId="row-schema"
              tone={state.data.schema_up_to_date ? "ok" : "warn"}
              value={
                state.data.schema_revision
                  ? `${state.data.schema_revision} (${state.data.schema_up_to_date ? t("upToDate") : t("latestIs", { v: state.data.schema_head ?? "?" })})`
                  : t("notCreated")
              }
            />
            {Object.entries(state.data.counts).map(([k, v]) => (
              <Row key={k} label={td(`count_${k}`, k)} value={formatNumber(lang, v)} testId={`count-${k}`} />
            ))}
          </dl>
          {!state.data.schema_up_to_date && (
            <p role="status" className="mt-3 rounded-md bg-warn-soft p-3 text-sm text-warn">
              {t("schemaOld")}
            </p>
          )}
        </>
      )}
    </Card>
  );
}
