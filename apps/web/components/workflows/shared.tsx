"use client";

import { Badge } from "@/components/ui";
import type { WorkflowItem, WorkflowRunStatus, WorkflowStepDef, WorkflowStepStatus } from "@/lib/api";
import type { Lang } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

const RUN_TONE: Record<WorkflowRunStatus, "neutral" | "accent" | "warn" | "danger" | "primary"> = {
  queued: "neutral",
  running: "primary",
  waiting_approval: "warn",
  waiting_retry: "warn",
  succeeded: "accent",
  failed: "danger",
  rejected: "neutral",
  cancelled: "neutral",
};

const STEP_TONE: Record<WorkflowStepStatus, "neutral" | "accent" | "warn" | "danger" | "primary"> = {
  pending: "neutral",
  running: "primary",
  waiting: "warn",
  succeeded: "accent",
  failed: "danger",
  skipped: "neutral",
};

export function RunStatusBadge({ status }: { status: WorkflowRunStatus }) {
  const { td } = usePrefs();
  return (
    <span data-testid="run-status" data-status={status}>
      <Badge tone={RUN_TONE[status] ?? "neutral"}>{td(`wfrun_${status}`, status)}</Badge>
    </span>
  );
}

export function StepStatusBadge({ status }: { status: WorkflowStepStatus }) {
  const { td } = usePrefs();
  return <Badge tone={STEP_TONE[status] ?? "neutral"}>{td(`wfstep_${status}`, status)}</Badge>;
}

/** Weekday names with the API's numbering: 0 = Monday … 6 = Sunday (1 Jan 2024 was a Monday). */
export function weekdayNames(lang: Lang): string[] {
  const f = new Intl.DateTimeFormat(lang === "ar" ? "ar-EG" : "en-GB", { weekday: "long", timeZone: "UTC" });
  return Array.from({ length: 7 }, (_, i) => f.format(new Date(Date.UTC(2024, 0, 1 + i))));
}

/** "Every day at 08:30" / "Every Sunday at 09:00" / "By hand only". */
export function useScheduleText() {
  const { t, lang } = usePrefs();
  const days = weekdayNames(lang);
  return (w: Pick<WorkflowItem, "trigger" | "trigger_time" | "trigger_weekday" | "trigger_monthday">) =>
    w.trigger === "monthly"
      ? t("wfMonthly", { day: w.trigger_monthday ?? 1, time: w.trigger_time ?? "—" })
      : w.trigger === "daily"
      ? t("wfDaily", { time: w.trigger_time ?? "—" })
      : w.trigger === "weekly"
        ? // Arabic reads "كل أحد" (every Sunday), not "كل الأحد": drop the article from the weekday name.
          t("wfWeekly", { day: lang === "ar" ? days[w.trigger_weekday ?? 0].replace(/^ال/, "") : days[w.trigger_weekday ?? 0], time: w.trigger_time ?? "—" })
        : t("wfManual");
}

/** A workflow's own words in the reader's language. */
export function pick(lang: Lang, en: string | null | undefined, ar: string | null | undefined): string {
  return (lang === "ar" ? ar || en : en || ar) ?? "";
}

export const aiSteps = (steps: WorkflowStepDef[]) => steps.filter((s) => s.type === "agent_task").length;
