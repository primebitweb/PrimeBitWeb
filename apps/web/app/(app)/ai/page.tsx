"use client";

import { useCallback, useState } from "react";
import { ConnectionCard, PauseCard, RunsLog, UsageCard } from "@/components/ai/ai-panels";
import { Guard } from "@/components/shell/app-shell";
import { ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { getAIStatus } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

function AIPage() {
  const { t } = usePrefs();
  const errorMessage = useErrorMessage();
  const load = useCallback(() => getAIStatus(), []);
  const { state, reload, setData } = useApi(load);
  const [runsKey, setRunsKey] = useState(0);
  const [last, setLast] = useState<typeof state | null>(null);
  if (state.kind === "ready" && state !== last) setLast(state);
  const shown = state.kind === "ready" ? state : last?.kind === "ready" ? last : null;

  const refresh = () => {
    setRunsKey((k) => k + 1);
    void getAIStatus()
      .then(setData)
      .catch(() => undefined);
  };

  return (
    <>
      <PageHeader title={t("aiTitle")} subtitle={t("aiSubtitle")} />
      {state.kind === "loading" && !shown && <Skeleton className="h-60 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {shown && (
        <div className="grid gap-6">
          <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
            <ConnectionCard status={shown.data} onChanged={refresh} />
            <div className="grid content-start gap-6">
              <UsageCard status={shown.data} />
              <PauseCard
                status={shown.data}
                onChanged={(s) => {
                  setData(s);
                  setRunsKey((k) => k + 1);
                }}
              />
            </div>
          </div>
          <RunsLog refreshKey={runsKey} />
        </div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <AIPage />
    </Guard>
  );
}
