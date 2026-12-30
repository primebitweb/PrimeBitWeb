"use client";

import { Fragment, type ReactNode, useState } from "react";
import { IconBell, IconChecklist, IconShieldCheck, IconTarget, IconWorkflow } from "@/components/icons";
import type { NotificationItem } from "@/lib/api";
import { formatRelative } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

type Vars = Record<string, string | number | boolean | null | undefined>;

/** "{by} asked for approval: {title}" -> nodes, each value isolated in <bdi> so Arabic and English mix cleanly. */
export function fill(template: string, vars: Vars): ReactNode[] {
  return template.split(/(\{[a-z_]+\})/g).map((part, i) => {
    const m = /^\{([a-z_]+)\}$/.exec(part);
    if (!m) return <Fragment key={i}>{part}</Fragment>;
    const v = vars[m[1]];
    return (
      <bdi key={i} className={m[1] === "title" || m[1] === "name" ? "font-semibold" : undefined}>
        {v === null || v === undefined ? "—" : String(v)}
      </bdi>
    );
  });
}

/** Text of a notification in the reader's current language (stored English title as fallback). */
export function useNotificationText() {
  const { t, td, lang } = usePrefs();
  const day = (iso: string) => new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { day: "numeric", month: "short" }).format(new Date(`${iso}T12:00:00`));

  return (n: NotificationItem, now: number): { text: ReactNode; detail: ReactNode | null } => {
    const p = n.params ?? {};
    // A workflow message is written by the workflow in both languages: show the reader's one as is.
    if (n.type === "workflow.notice" && (p.message_en || p.message_ar)) {
      const msg = String((lang === "ar" ? p.message_ar : p.message_en) || p.message_en || p.message_ar);
      return {
        text: <bdi className="whitespace-pre-line">{msg}</bdi>,
        detail: fill(t("nd_workflow"), { name: p.workflow, code: p.code }),
      };
    }
    const key = n.type === "approval.requested" && p.by_agent ? "n_approval.requested_agent" : `n_${n.type}`;
    const template = td(key, "");
    // Unknown type, or a notification saved before 5.8 without values: show the stored title.
    if (!template || Object.keys(p).length === 0) return { text: <bdi>{n.title}</bdi>, detail: n.body ? <bdi>{n.body}</bdi> : null };
    const text = fill(template, p);
    const parts: ReactNode[] = [];
    const code = typeof p.code === "string" ? p.code : null;
    if (code) parts.push(<bdi key="code" className="font-mono">{code}</bdi>);
    switch (n.type) {
      case "approval.requested":
        if (p.action) parts.push(td(`perm_${p.action}`, String(p.action)));
        if (p.risk) parts.push(td(`risk_${p.risk}`, String(p.risk)));
        break;
      case "approval.expiring":
        if (typeof p.expires_at === "string") parts.push(fill(t("nd_expires"), { when: formatRelative(lang, p.expires_at, now) }));
        break;
      case "approval.approved":
      case "approval.rejected":
      case "approval.cancelled":
        if (p.note) parts.push(fill(t(n.type === "approval.rejected" ? "nd_reason" : "nd_note"), { reason: p.note, note: p.note }));
        break;
      case "task.assigned":
      case "task.due_today":
        if (typeof p.due_date === "string" && n.type === "task.assigned") parts.push(fill(t("nd_due"), { date: day(p.due_date) }));
        break;
      case "task.overdue":
        if (typeof p.due_date === "string") parts.push(fill(t("nd_was_due"), { date: day(p.due_date) }));
        break;
      case "lead.follow_up_due":
        if (p.note) parts.push(<bdi key="note">{String(p.note)}</bdi>);
        break;
      case "lead.received":
        if (p.service) parts.push(<bdi key="service">{String(p.service)}</bdi>);
        if (p.message) parts.push(<bdi key="message">{String(p.message).length > 120 ? `${String(p.message).slice(0, 120)}…` : String(p.message)}</bdi>);
        break;
      case "workflow.failed":
        if (p.error) parts.push(td(`err_${p.error}`, String(p.error)));
        break;
      case "team.announcement":
        // the whole approved message; the run itself is only for people who manage workflows
        parts.length = 0;
        if (p.content) parts.push(<bdi key="content" className="whitespace-pre-line">{String(p.content)}</bdi>);
        break;
      case "system.emergency_stop_on":
        if (p.reason) parts.push(fill(t("nd_reason"), { reason: p.reason }));
        break;
    }
    const detail = parts.length
      ? parts.map((x, i) => (
          <Fragment key={i}>
            {i > 0 && " · "}
            {x}
          </Fragment>
        ))
      : null;
    return { text, detail };
  };
}

const severityClass: Record<NotificationItem["severity"], string> = {
  info: "bg-primary/10 text-primary",
  success: "bg-accent-soft text-accent",
  warning: "bg-warn-soft text-warn",
  error: "bg-danger-soft text-danger",
};

export function NotificationIcon({ n }: { n: NotificationItem }) {
  const Icon = n.category === "approvals" ? IconShieldCheck : n.category === "tasks" ? IconChecklist : n.category === "leads" ? IconTarget : n.category === "workflows" ? IconWorkflow : IconBell;
  return (
    <span className={`grid h-8 w-8 shrink-0 place-items-center ${severityClass[n.severity] ?? severityClass.info}`} aria-hidden="true">
      <Icon className="h-4 w-4" />
    </span>
  );
}

/** One notification. Clicking opens what it is about (and marks it read); the dot toggles read/unread. */
export function NotificationRow({
  n,
  onOpen,
  onToggle,
  compact,
}: {
  n: NotificationItem;
  onOpen: (n: NotificationItem) => void;
  onToggle?: (n: NotificationItem) => void;
  compact?: boolean;
}) {
  const { t, lang } = usePrefs();
  const text = useNotificationText();
  const [now] = useState(() => Date.now());
  const { text: main, detail } = text(n, now);
  const unread = n.read_at === null;
  return (
    <div className={`group flex items-start gap-3 px-4 ${compact ? "py-2.5" : "py-3"} ${unread ? "bg-primary/[0.04]" : ""} hover:bg-surface-2`} data-testid="notification" data-unread={unread ? "true" : "false"} data-type={n.type}>
      <NotificationIcon n={n} />
      <button type="button" onClick={() => onOpen(n)} className="min-w-0 flex-1 text-start" data-testid="notification-open">
        <span className={`block text-sm leading-snug ${unread ? "text-fg" : "text-muted"}`} data-testid="notification-text">
          {main}
        </span>
        {detail && (
          <span className={`mt-0.5 block text-xs text-muted ${compact ? "line-clamp-1" : ""}`} data-testid="notification-detail">
            {detail}
          </span>
        )}
        <span className="mt-1 block text-xs text-muted tabular-nums">
          <bdi>{formatRelative(lang, n.created_at, now)}</bdi>
        </span>
      </button>
      {onToggle ? (
        <button
          type="button"
          onClick={() => onToggle(n)}
          title={unread ? t("nfMarkRead") : t("nfMarkUnread")}
          aria-label={unread ? t("nfMarkRead") : t("nfMarkUnread")}
          className="grid h-8 w-8 shrink-0 place-items-center rounded-md hover:bg-surface"
          data-testid="notification-toggle"
        >
          <span className={`h-2.5 w-2.5 rounded-full ${unread ? "bg-primary" : "border border-border"}`} />
        </button>
      ) : (
        unread && <span className="mt-2 h-2.5 w-2.5 shrink-0 rounded-full bg-primary" aria-label={t("nfUnreadDot")} />
      )}
    </div>
  );
}
