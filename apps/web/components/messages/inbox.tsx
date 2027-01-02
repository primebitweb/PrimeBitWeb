"use client";

/** Phase 15.2: replies, «إلغاء» answers, auto-replies and bounces read from the company inbox (read-only). */
import Link from "next/link";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBox, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { checkInbox, getInboxStatus, type InboundEmail, type InboundKind, type InboxStatus, listInbox } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const TONE: Record<InboundKind, "accent" | "danger" | "neutral" | "primary"> = { reply: "accent", unsubscribe: "danger", bounce: "danger", auto_reply: "neutral" };

export function InboundKindBadge({ kind }: { kind: InboundKind }) {
  const { t } = usePrefs();
  return <Badge tone={TONE[kind]}>{t(`inKind_${kind}`)}</Badge>;
}

function StatusCard({ s, onChecked }: { s: InboxStatus; onChecked: (x: InboxStatus) => void }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const errCode = s.error?.split(":")[0] ?? null;

  async function check() {
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      const r = await checkInbox();
      onChecked(r);
      setMsg(t("inChecked", { n: r.result.looked_at, kept: r.result.kept }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("inStatusTitle")} id="inbox-status-title">
      <div className="grid gap-2 text-sm" data-testid="inbox-status">
        {!s.enabled ? (
          <p className="text-warn" data-testid="inbox-off">{t(s.configured ? "inOff" : "inNotConfigured")}</p>
        ) : (
          <p>
            <Badge tone={s.error ? "danger" : "accent"}>{t(s.error ? "inProblem" : "inOn")}</Badge>{" "}
            <bdi dir="ltr">{s.user}</bdi> · {t("inEvery", { n: s.poll_minutes })}
            {s.checked_at && <> · {t("inLastCheck")} <bdi>{formatDateTime(lang, s.checked_at)}</bdi></>}
          </p>
        )}
        {s.error && <p role="alert" className="text-danger" data-testid="inbox-error">{td(`inErr_${errCode}`, s.error)}</p>}
        <p className="text-xs text-muted">
          {t("inWeek")} {(["reply", "unsubscribe", "auto_reply", "bounce"] as const).map((k) => `${t(`inKind_${k}`)} ${s.last_7_days[k]}`).join(" · ")}
        </p>
        <p className="text-xs text-muted">{t("inHowItWorks")}</p>
        {s.enabled && session.can("approvals.decide") && (
          <div className="flex flex-wrap items-center gap-2">
            <Button disabled={busy} onClick={() => void check()} data-testid="inbox-check">{busy ? t("inChecking") : t("inCheckNow")}</Button>
            {msg && <span role="status" data-testid="inbox-checked">{msg}</span>}
          </div>
        )}
        {error && <p role="alert" className="text-danger">{error}</p>}
      </div>
    </Card>
  );
}

function InboundRow({ r }: { r: InboundEmail }) {
  const { t, lang } = usePrefs();
  return (
    <li className="grid gap-1 py-3" data-testid="inbound-row" data-kind={r.kind}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="flex flex-wrap items-center gap-2">
          <InboundKindBadge kind={r.kind} />
          {r.target ? <Link href={r.target.link} className="font-semibold text-primary hover:underline" dir="auto">{r.target.name}</Link>
            : <bdi dir="ltr" className="font-semibold">{r.from_email}</bdi>}
          {r.target && <bdi dir="ltr" className="text-xs text-muted">{r.from_email}</bdi>}
          {r.message && <Link href={`/messages/${r.message.id}`} className="font-mono text-xs text-muted hover:underline">{t("inAnswerTo")} {r.message.code}</Link>}
        </span>
        <span className="text-xs text-muted"><bdi>{formatDateTime(lang, r.received_at)}</bdi></span>
      </div>
      {r.subject && <p className="text-sm font-semibold" dir="auto">{r.subject}</p>}
      {r.text && <p className="line-clamp-6 whitespace-pre-line text-sm" dir="auto" data-testid="inbound-text">{r.text}</p>}
    </li>
  );
}

const FILTERS = ["", "reply", "unsubscribe", "bounce", "auto_reply"] as const;

export function InboxPage() {
  const { t } = usePrefs();
  const errorMessage = useErrorMessage();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("");
  const loadStatus = useCallback(() => getInboxStatus(), []);
  const status = useApi(loadStatus);
  const load = useCallback(() => listInbox(filter || undefined), [filter]);
  const { state, reload } = useApi(load);
  return (
    <>
      <PageHeader title={t("inTitle")} subtitle={t("inSubtitle")} />
      <div className="grid gap-4">
        {status.state.kind === "ready" && <StatusCard s={status.state.data} onChecked={(x) => { status.setData(x); void reload(); }} />}
        <div className="flex flex-wrap gap-2" role="group">
          {FILTERS.map((f) => (
            <Button key={f || "all"} variant={filter === f ? "primary" : undefined} onClick={() => setFilter(f)} data-testid={`inbox-filter-${f || "all"}`}>
              {f ? t(`inKind_${f}`) : t("msgFilter_all")}
            </Button>
          ))}
        </div>
        {state.kind === "loading" && <Skeleton className="h-40 w-full" />}
        {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
        {state.kind === "ready" && (
          <Card>
            {state.data.length === 0 ? <p className="text-sm text-muted" data-testid="inbox-empty">{t("inNone")}</p> : (
              <ul className="divide-y divide-border" data-testid="inbox-list">{state.data.map((r) => <InboundRow key={r.id} r={r} />)}</ul>
            )}
          </Card>
        )}
      </div>
    </>
  );
}
