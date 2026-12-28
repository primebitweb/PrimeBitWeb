"use client";

import { useState } from "react";
import { IconAlert } from "@/components/icons";
import { Badge } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { getWorkflowEngine } from "@/lib/api";
import { formatRelative } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

/** Is the background engine running, and is the emergency stop holding everything? */
export function EngineCard() {
  const { t, lang } = usePrefs();
  const { state } = useApi(getWorkflowEngine);
  const [now] = useState(() => Date.now());
  if (state.kind !== "ready") return null;
  const e = state.data;
  return (
    <div className="mb-4 grid gap-2" data-testid="workflow-engine" data-running={e.worker_running ? "true" : "false"}>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="label">{t("wfEngine")}</span>
        {e.worker_running ? (
          <>
            <Badge tone="accent">{t("wfEngineOn", { s: e.poll_seconds })}</Badge>
            {e.last_tick_at && <span className="text-xs text-muted tabular-nums">{t("wfEngineLastTick", { when: formatRelative(lang, e.last_tick_at, now) })}</span>}
          </>
        ) : (
          <Badge tone="warn">{t("wfOff")}</Badge>
        )}
      </div>
      {!e.worker_running && (
        <p className="flex items-start gap-2 rounded-md bg-warn-soft px-3 py-2 text-sm text-warn" role="status">
          <IconAlert className="mt-0.5 h-4 w-4 shrink-0" /> {t("wfEngineOff")}
        </p>
      )}
      {e.worker_running && e.last_error && (
        <p className="text-xs text-danger" dir="auto">
          {t("wfEngineError", { error: e.last_error })}
        </p>
      )}
      {e.emergency_stop && (
        <p className="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-sm text-danger" role="status" data-testid="workflow-emergency">
          <IconAlert className="mt-0.5 h-4 w-4 shrink-0" /> {t("wfEmergency")}
        </p>
      )}
    </div>
  );
}
