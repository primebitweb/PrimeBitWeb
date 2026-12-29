"use client";

import { useCallback, useState } from "react";
import { Badge, Button, Card, ConfirmDialog, Skeleton, useApiErrorText } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type AgentDetail as Agent, getAgentDefaults, restoreAgentDefaults } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

/** Does this AI employee still have the tools, permissions and memory it was built with? One click puts them back. */
export function AgentDefaultsCard({ agent, canManage, onRestored }: { agent: Agent; canManage: boolean; onRestored: (a: Agent) => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  // re-read whenever the employee changes (tools or permissions saved elsewhere on the page)
  const load = useCallback(() => getAgentDefaults(agent.key), [agent.key, agent.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  const { state } = useApi(load);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (state.kind === "loading") return <Card title={t("dfTitle")} id="defaults-title"><Skeleton className="h-16 w-full" /></Card>;
  if (state.kind === "error" || !state.data.has_defaults) return null; // employees created here have no defaults
  const d = state.data;
  const rows: { label: string; items: string[]; tone: "danger" | "warn"; kind: "tool" | "perm" }[] = [
    { label: t("dfToolsMissing"), items: d.tools_missing, tone: "danger", kind: "tool" },
    { label: t("dfPermsMissing"), items: d.permissions_missing, tone: "danger", kind: "perm" },
    { label: t("dfToolsExtra"), items: d.tools_extra, tone: "warn", kind: "tool" },
    { label: t("dfPermsExtra"), items: d.permissions_extra, tone: "warn", kind: "perm" },
  ];

  async function restore() {
    setBusy(true);
    setError(null);
    try {
      onRestored(await restoreAgentDefaults(agent.key));
      setConfirm(false);
    } catch (err) {
      setError(errorText(err));
      setConfirm(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("dfTitle")} id="defaults-title">
      <div className="grid gap-3 text-sm" data-testid="agent-defaults" data-matches={d.matches ? "true" : "false"}>
        {d.matches ? (
          <p className="text-accent" data-testid="defaults-ok">✓ {t("dfMatches")}</p>
        ) : (
          <>
            <p className="text-warn">{t("dfDiffers")}</p>
            {rows
              .filter((r) => r.items.length > 0)
              .map((r) => (
                <div key={r.label}>
                  <p className="text-xs text-muted">{r.label}</p>
                  <p className="mt-1 flex flex-wrap gap-1.5">
                    {r.items.map((k) => (
                      <Badge key={k} tone={r.tone}>{td(r.kind === "tool" ? `tool_${k}` : `perm_${k}`, k)}</Badge>
                    ))}
                  </p>
                </div>
              ))}
            {d.memory_differs && <p className="text-xs text-muted">{t("dfMemory")}</p>}
          </>
        )}
        <p className="text-xs text-muted">{t("dfHint")}</p>
        {canManage && (
          <Button onClick={() => setConfirm(true)} disabled={busy || d.matches} data-testid="defaults-restore">
            {t("dfRestore")}
          </Button>
        )}
        {error && (
          <p role="alert" className="text-danger">
            {error}
          </p>
        )}
      </div>
      <ConfirmDialog
        open={confirm}
        title={t("dfRestore")}
        message={t("dfConfirm")}
        confirmLabel={t("dfRestore")}
        busy={busy}
        onConfirm={() => void restore()}
        onClose={() => setConfirm(false)}
      />
    </Card>
  );
}
