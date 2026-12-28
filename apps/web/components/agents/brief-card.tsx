"use client";

import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Card, useApiErrorText } from "@/components/ui";
import { type DashboardSummary, runAgentTask } from "@/lib/api";
import { formatNumber, formatRelative } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

type Brief = NonNullable<DashboardSummary["brief"]>;

/** The Executive Assistant's latest brief on the dashboard, with a button for today's brief. */
export function BriefCard({ brief }: { brief: Brief }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [latest, setLatest] = useState(brief.latest);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const name = lang === "ar" ? brief.agent_name_ar ?? brief.agent_name : brief.agent_name;
  const href = `/agents/${brief.agent_key}`;
  const active = brief.status === "active";

  async function run() {
    setRunning(true);
    setError(null);
    try {
      const task = await runAgentTask(brief.agent_key, "daily_brief");
      if (task.status === "succeeded" && task.report) {
        setNow(Date.now());
        setLatest({
          id: task.id, code: task.code, kind: task.kind, finished_at: task.finished_at ?? task.started_at, summary: task.report.summary,
          priorities: (task.report.priorities ?? []).slice(0, 3), escalations: (task.report.escalations ?? []).length, unknown_refs: (task.checks.unknown_refs ?? []).length,
        });
      } else {
        setError(td(`err_${task.error_code}`, task.error_message ?? ""));
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRunning(false);
    }
  }

  return (
    <Card
      title={t("dbBriefTitle")}
      id="brief-title"
      className="mt-6"
      action={
        <span className="flex items-center gap-2">
          {active && (
            <Button onClick={() => void run()} disabled={running} data-testid="brief-run">
              {running ? "…" : t("kind_daily_brief")}
            </Button>
          )}
          <Link href={href} className="text-sm font-semibold text-primary hover:underline">
            {t("dbBriefOpen")}
          </Link>
        </span>
      }
    >
      <div data-testid="brief-card">
        {running && (
          <p role="status" className="mb-3 flex items-center gap-2 text-sm text-muted">
            <span className="h-2 w-2 animate-pulse rounded-full bg-primary" aria-hidden />
            {t("awWorking", { name })}
          </p>
        )}
        {error && <p role="alert" className="mb-3 text-sm text-danger">{error}</p>}
        {!latest ? (
          <p className="text-sm text-muted" data-testid="brief-empty">
            {active ? t("dbBriefEmpty", { name }) : t("dbBriefNotActive", { name })}
          </p>
        ) : (
          <div className="grid gap-3">
            <p className="text-xs text-muted">
              {name} · {td(`kind_${latest.kind}`, latest.kind)} · <bdi>{formatRelative(lang, latest.finished_at, now)}</bdi>
            </p>
            <p className="text-sm leading-relaxed" dir="auto" data-testid="brief-summary">
              {latest.summary}
            </p>
            {latest.priorities.length > 0 && (
              <ol className="grid list-decimal gap-1 ps-5 text-sm" data-testid="brief-priorities">
                {latest.priorities.map((p, i) => (
                  <li key={i} dir="auto">
                    {p.title}
                    {p.ref && (
                      <>
                        {" "}
                        <bdi dir="ltr" className="font-mono text-xs text-muted">{p.ref}</bdi>
                      </>
                    )}
                  </li>
                ))}
              </ol>
            )}
            <div className="flex flex-wrap gap-2">
              {latest.escalations > 0 && <Badge tone="warn">{t("dbBriefMore", { n: formatNumber(lang, latest.escalations) })}</Badge>}
              {latest.unknown_refs > 0 && <Badge tone="danger">⚠ {t("rpUnknownBadge")}: {formatNumber(lang, latest.unknown_refs)}</Badge>}
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}
