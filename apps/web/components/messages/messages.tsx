"use client";

/** Phase 13.2: messages to leads and clients written by AI employees, by their job; sent only with an approval.
 *  Phase 15.1: or on WhatsApp: the employee writes it, the CEO opens it in WhatsApp, sends it himself and marks it sent. */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  type AgentMessaging,
  getAgentMessaging,
  getMessage,
  listMessages,
  markWhatsappSent,
  type MessageChannel,
  type MessageKind,
  type MessageStatus,
  type MessageTarget,
  type MessagingMode,
  type OutMessage,
  rejectMessage,
  sendMessage,
  setAgentFollowUps,
  setAgentMessaging,
  whatsappUrl,
  writeMessage,
} from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const tone = (s: MessageStatus) =>
  (s === "sent" ? "accent" : s === "pending_approval" || s === "ready" ? "primary" : s.endsWith("failed") || s === "rejected" ? "danger" : "neutral") as
    "accent" | "primary" | "danger" | "neutral";
const working = (s: MessageStatus) => s === "queued" || s === "drafting";

export function MessageStatusBadge({ status }: { status: MessageStatus }) {
  const { t } = usePrefs();
  return <Badge tone={tone(status)}>{t(`msgStatus_${status}`)}</Badge>;
}

/** One message: what the employee wrote, and for the CEO: edit, send, reject. */
export function MessageCard({ initial, onChanged }: { initial: OutMessage; onChanged?: (m: OutMessage) => void }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const canDecide = session.can("approvals.decide");
  const [m, setM] = useState(initial);
  const [subject, setSubject] = useState(initial.subject ?? "");
  const [body, setBody] = useState(initial.body ?? "");
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [opened, setOpened] = useState(false);
  const [seen, setSeen] = useState(initial);
  if (initial !== seen) {   // a newer copy from the parent
    setSeen(initial);
    setM(initial);
    setSubject(initial.subject ?? "");
    setBody(initial.body ?? "");
  }

  useEffect(() => {
    if (!working(m.status)) return;
    const id = window.setInterval(() => {
      void getMessage(m.id).then((x) => {
        setM(x);
        setSubject(x.subject ?? "");
        setBody(x.body ?? "");
        if (!working(x.status)) onChanged?.(x);
      }).catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(id);
  }, [m.id, m.status, onChanged]);

  async function act(f: () => Promise<OutMessage>) {
    setBusy(true);
    setError(null);
    try {
      const x = await f();
      setM(x);
      onChanged?.(x);
    } catch (err) {
      setError(errorText(err));
      void getMessage(m.id).then(setM).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  const wa = m.channel === "whatsapp";
  const waiting = m.status === "pending_approval" || m.status === "send_failed";
  const editable = waiting && canDecide;
  const waReady = wa && m.status === "ready" && canDecide;
  const waText = body.trim() + (m.whatsapp_footer ?? "");
  const agentName = m.agent ? (lang === "ar" && m.agent.name_ar) || m.agent.name : "";
  return (
    <div className="grid gap-3 border border-border p-3" data-testid="message-card" data-status={m.status}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="flex flex-wrap items-center gap-2">
          <MessageStatusBadge status={m.status} />
          {m.auto && <Badge>{t("msgAuto")}</Badge>}
          {m.scheduled && <span data-testid="message-scheduled"><Badge>{t("msgScheduled")}</Badge></span>}
          {wa && <Badge tone="accent">{t("msgChannel_whatsapp")}</Badge>}
          <span className="font-semibold">{t(`msgKind_${m.kind}`)}</span>
          <span className="text-muted">
            · 🤖 {agentName} · <bdi dir="ltr" data-testid="message-to">{wa ? m.to_phone : m.to_email}</bdi>
            {m.target && <> · <Link href={m.target.link} className="text-primary hover:underline" dir="auto">{m.target.name}</Link></>}
          </span>
        </span>
        <span className="text-xs text-muted">
          <bdi className="font-mono">{m.code}</bdi>
          {m.sent_at && <> · {t("msgSentAt")} <bdi>{formatDateTime(lang, m.sent_at)}</bdi></>}
        </span>
      </div>
      {m.instructions && <p className="border-s-2 border-warn ps-3 text-sm" dir="auto"><span className="label block">{t("msgYourNote")}</span>{m.instructions}</p>}
      {working(m.status) && (
        <p className="flex items-center gap-2 text-sm" role="status" data-testid="message-writing">
          <span className="h-2 w-2 animate-pulse rounded-full bg-primary" />
          {t("msgWriting", { name: agentName })}
        </p>
      )}
      {(m.status === "draft_failed" || m.status === "send_failed") && (
        <p role="alert" className="text-sm text-danger">{td(`err_${m.error_code}`, m.error_message || t("errGeneric"))}</p>
      )}
      {m.subject && (editable ? (
        <div className="grid gap-2">
          <Field label={t("msgSubject")}>
            <input value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={200} dir="auto" className={inputClass} data-testid="message-subject" />
          </Field>
          <Field label={t("msgBody")}>
            <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={9} maxLength={5000} dir="auto" className={`${inputClass} !h-auto py-2`} data-testid="message-body" />
          </Field>
        </div>
      ) : (
        <div className="grid gap-1">
          <p className="font-semibold" dir="auto">{m.subject}</p>
          <p className="whitespace-pre-line text-sm" dir="auto" data-testid="message-text">{m.body}</p>
        </div>
      ))}
      {wa && m.body && (waReady ? (
        <Field label={t("msgBody")}>
          <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={6} maxLength={2000} dir="auto" className={`${inputClass} !h-auto py-2`} data-testid="message-body" />
        </Field>
      ) : (
        <p className="whitespace-pre-line text-sm" dir="auto" data-testid="message-text">{m.body}</p>
      ))}
      {waReady && m.whatsapp_footer && <p className="whitespace-pre-line text-xs text-muted" dir="auto">{t("msgWaFooter")} {m.whatsapp_footer.trim()}</p>}
      {m.error_code === "bounced" && m.status === "sent" && <p role="alert" className="text-sm text-danger" data-testid="message-bounced">{t("msgBounced")}</p>}
      {m.replies.length > 0 && (
        <div className="grid gap-2 border-s-2 border-accent bg-surface-2 p-3" data-testid="message-replies">
          {m.replies.map((r) => (
            <div key={r.id} className="grid gap-1 text-sm">
              <span className="text-xs text-muted">
                {t(`inKind_${r.kind}`)} · <bdi dir="ltr">{r.from_email}</bdi> · <bdi>{formatDateTime(lang, r.received_at)}</bdi>
              </span>
              {r.text && <p className="whitespace-pre-line" dir="auto">{r.text}</p>}
            </div>
          ))}
        </div>
      )}
      {m.notes && (m.notes.questions.length > 0 || m.notes.assumptions.length > 0) && (
        <ul className="list-disc ps-5 text-xs text-muted" dir="auto">
          {[...m.notes.questions, ...m.notes.assumptions].map((x, i) => <li key={i}>{x}</li>)}
        </ul>
      )}
      {editable && !rejecting && (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" disabled={busy || subject.trim().length < 1 || body.trim().length < 20}
            onClick={() => void act(() => sendMessage(m.id, subject.trim() !== m.subject || body.trim() !== m.body ? { subject: subject.trim(), body: body.trim() } : {}))}
            data-testid="message-send">
            {m.status === "send_failed" ? t("msgSendAgain") : t("msgApproveSend")}
          </Button>
          <Button className="text-danger" disabled={busy} onClick={() => setRejecting(true)} data-testid="message-reject">{t("msgReject")}</Button>
          <span className="text-xs text-muted">{t("msgSendHint")}</span>
        </div>
      )}
      {waReady && !rejecting && (
        <div className="grid gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <a href={whatsappUrl(m.to_phone ?? "", waText)} target="_blank" rel="noopener noreferrer" onClick={() => setOpened(true)}
              aria-disabled={body.trim().length < 20}
              className={`inline-flex h-10 items-center gap-2 px-4 text-sm font-semibold text-white ${body.trim().length < 20 ? "pointer-events-none bg-[#25D366]/50" : "bg-[#1DA851] hover:bg-[#178A43]"}`}
              data-testid="message-open-whatsapp">
              {t("msgOpenWhatsapp")}
            </a>
            <Button variant={opened ? "primary" : undefined} disabled={busy || body.trim().length < 20}
              onClick={() => void act(() => markWhatsappSent(m.id, body.trim() !== m.body ? body.trim() : undefined))} data-testid="message-wa-sent">
              {t("msgWaSent")}
            </Button>
            <Button className="text-danger" disabled={busy} onClick={() => setRejecting(true)} data-testid="message-reject">{t("msgReject")}</Button>
          </div>
          <p className="text-xs text-muted">{t(opened ? "msgWaHintOpened" : "msgWaHint")}</p>
        </div>
      )}
      {rejecting && (
        <div className="flex flex-wrap items-end gap-2">
          <Field label={t("msgRejectWhy")}>
            <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} dir="auto" className={inputClass} data-testid="message-reject-note" />
          </Field>
          <Button variant="primary" disabled={busy || !note.trim()} onClick={() => void act(() => rejectMessage(m.id, note.trim()))} data-testid="message-reject-confirm">{t("msgReject")}</Button>
          <Button onClick={() => setRejecting(false)}>{t("cancel")}</Button>
        </div>
      )}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </div>
  );
}

/** The messages about one record, and a button to ask the right employee for a new one. */
export function RecordMessages({ target, kinds, testId }: { target: MessageTarget; kinds: MessageKind[]; testId?: string }) {
  const { t } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const key = JSON.stringify(target);
  const load = useCallback(() => listMessages(JSON.parse(key) as MessageTarget), [key]);
  const { state, reload } = useApi(load);
  const [kind, setKind] = useState<MessageKind | null>(null);
  const [channel, setChannel] = useState<MessageChannel>("email");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canWrite = session.can("agents.run");
  const canRead = session.can("approvals.read");
  if (!canRead) return null;

  async function write(k: MessageKind) {
    setBusy(true);
    setError(null);
    try {
      await writeMessage({ ...target, kind: k, instructions: text.trim() || null, channel });
      setKind(null);
      setText("");
      await reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("msgTitle")} id="messages-title">
      <div className="grid gap-3" data-testid={testId ?? "record-messages"}>
        {canWrite && (
          <div className="grid gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm" role="radiogroup" aria-label={t("msgChannel")}>
              <span className="label">{t("msgChannel")}</span>
              {(["email", "whatsapp"] as const).map((c) => (
                <label key={c} className={`flex cursor-pointer items-center gap-1.5 border px-2 py-1 ${channel === c ? "border-primary font-semibold" : "border-border"}`}>
                  <input type="radio" name={`channel-${key}`} checked={channel === c} onChange={() => setChannel(c)} data-testid={`channel-${c}`} />
                  {t(`msgChannel_${c}`)}
                </label>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              {kinds.map((k) => (
                <Button key={k} variant={kind === k ? "primary" : undefined} disabled={busy} onClick={() => (k === "support_reply" ? setKind(k) : void write(k))} data-testid={`write-${k}`}>
                  {t(`msgWrite_${k}`)}
                </Button>
              ))}
            </div>
            {kind === "support_reply" && (
              <div className="grid gap-2">
                <Field label={t("msgWhatAsked")}>
                  <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={3000} dir="auto" className={`${inputClass} !h-auto py-2`} data-testid="write-instructions" />
                </Field>
                <div>
                  <Button variant="primary" disabled={busy || !text.trim()} onClick={() => void write("support_reply")} data-testid="write-go">{t("msgWrite_support_reply")}</Button>
                </div>
              </div>
            )}
            <p className="text-xs text-muted">{t(channel === "whatsapp" ? "msgWriteHintWa" : "msgWriteHint")}</p>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        {state.kind === "loading" && <Skeleton className="h-16 w-full" />}
        {state.kind === "ready" && state.data.length === 0 && <p className="text-sm text-muted">{t("msgNone")}</p>}
        {state.kind === "ready" && state.data.map((m) => <MessageCard key={m.id} initial={m} />)}
      </div>
    </Card>
  );
}

const FILTERS = ["open", "ready", "pending_approval", "sent", ""] as const;

export function MessagesPage() {
  const { t } = usePrefs();
  const errorMessage = useErrorMessage();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("open");
  const load = useCallback(() => listMessages(filter ? { status: filter } : {}), [filter]);
  const { state, reload } = useApi(load);
  return (
    <>
      <PageHeader title={t("msgPageTitle")} subtitle={t("msgPageSubtitle")} />
      <div className="mb-4 flex flex-wrap gap-2" role="group">
        {FILTERS.map((f) => (
          <Button key={f || "all"} variant={filter === f ? "primary" : undefined} onClick={() => setFilter(f)} data-testid={`msg-filter-${f || "all"}`}>
            {t(`msgFilter_${f || "all"}`)}
          </Button>
        ))}
      </div>
      {state.kind === "loading" && <Skeleton className="h-40 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && (
        <div className="grid gap-3" data-testid="messages-list">
          {state.data.length === 0 && <Card><p className="text-sm text-muted">{t("msgNone")}</p></Card>}
          {state.data.map((m) => <MessageCard key={m.id} initial={m} />)}
        </div>
      )}
    </>
  );
}

export function MessagePage({ id }: { id: string }) {
  const { t } = usePrefs();
  const errorMessage = useErrorMessage();
  const load = useCallback(() => getMessage(id), [id]);
  const { state } = useApi(load);
  return (
    <>
      <Link href="/messages" className="mb-4 inline-flex text-sm font-semibold text-primary hover:underline">{t("msgAll")}</Link>
      {state.kind === "loading" && <Skeleton className="h-40 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
      {state.kind === "ready" && <MessageCard initial={state.data} />}
    </>
  );
}

const MODES: MessagingMode[] = ["off", "approval", "auto"];

/** On an AI employee's page: may it send messages, and how. */
export function MessagingCard({ agentKey }: { agentKey: string }) {
  const { t } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const load = useCallback(() => getAgentMessaging(agentKey), [agentKey]);
  const { state, setData } = useApi(load);
  const [mode, setMode] = useState<MessagingMode | null>(null);
  const [limit, setLimit] = useState<number | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (state.kind !== "ready" || state.data.kinds.length === 0) return null;
  const s: AgentMessaging = state.data;
  const canManage = session.can("agents.manage");
  const m = mode ?? s.mode;
  const l = limit ?? s.daily_limit;
  const dirty = m !== s.mode || l !== s.daily_limit;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      setData(await setAgentMessaging(agentKey, { mode: m, daily_limit: l, confirm_auto: confirm }));
      setMode(null);
      setLimit(null);
      setConfirm(false);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("msgSettingsTitle")} id="messaging-title">
      <div className="grid gap-3 text-sm" data-testid="messaging-card">
        <p className="text-muted">{t("msgSettingsKinds", { kinds: s.kinds.map((k) => t(`msgKind_${k}`)).join("، ") })}</p>
        {!s.email_configured && <p className="text-warn">{t("msgNoEmail")}</p>}
        <fieldset className="grid gap-2" disabled={!canManage}>
          {MODES.map((x) => (
            <label key={x} className={`flex items-start gap-2 border p-2 ${m === x ? "border-primary" : "border-border"}`}>
              <input type="radio" name={`mode-${agentKey}`} className="mt-1" checked={m === x} onChange={() => setMode(x)} data-testid={`messaging-${x}`} />
              <span>
                <span className="font-semibold">{t(`msgMode_${x}`)}</span>
                <span className="block text-xs text-muted">{t(`msgModeHint_${x}`)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {m === "auto" && (
          <div className="grid gap-2 bg-warn-soft p-3">
            <Field label={t("msgDailyLimit")}>
              <input type="number" min={1} max={100} value={l} onChange={(e) => setLimit(Number(e.target.value))} className={inputClass} disabled={!canManage} data-testid="messaging-limit" />
            </Field>
            {s.mode === "auto" && <p className="text-xs">{t("msgSentToday", { n: s.sent_auto_today, max: s.daily_limit })}</p>}
            {s.mode !== "auto" && (
              <label className="flex items-start gap-2">
                <input type="checkbox" className="mt-1" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} data-testid="messaging-confirm" />
                <span>{t("msgAutoConfirm")}</span>
              </label>
            )}
          </div>
        )}
        {canManage && dirty && (
          <div>
            <Button variant="primary" disabled={busy || (m === "auto" && s.mode !== "auto" && !confirm)} onClick={() => void save()} data-testid="messaging-save">{t("save")}</Button>
          </div>
        )}
        {error && <p role="alert" className="text-danger">{error}</p>}
        {s.follow_ups.available && <FollowUps agentKey={agentKey} s={s} canManage={canManage} onSaved={setData} />}
      </div>
    </Card>
  );
}

/** Phase 15.3: follow-ups written by themselves to leads who didn't answer. */
function FollowUps({ agentKey, s, canManage, onSaved }: { agentKey: string; s: AgentMessaging; canManage: boolean; onSaved: (x: AgentMessaging) => void }) {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const f = s.follow_ups;
  const [on, setOn] = useState(f.on);
  const [days, setDays] = useState(f.after_days);
  const [max, setMax] = useState(f.max);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dirty = on !== f.on || days !== f.after_days || max !== f.max;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const x = await setAgentFollowUps(agentKey, { on, after_days: days, max });
      onSaved(x);
      setOn(x.follow_ups.on);
      setDays(x.follow_ups.after_days);
      setMax(x.follow_ups.max);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-2 border-t border-border pt-3" data-testid="follow-ups">
      <p className="font-semibold">{t("fuTitle")}</p>
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" checked={on} disabled={!canManage} onChange={(e) => setOn(e.target.checked)} data-testid="follow-ups-on" />
        <span>{t("fuOn")}</span>
      </label>
      {on && (
        <div className="grid gap-2 sm:grid-cols-2">
          <Field label={t("fuAfterDays")}>
            <input type="number" min={1} max={30} value={days} disabled={!canManage} onChange={(e) => setDays(Number(e.target.value))} className={inputClass} data-testid="follow-ups-days" />
          </Field>
          <Field label={t("fuMax")}>
            <select value={max} disabled={!canManage} onChange={(e) => setMax(Number(e.target.value))} className={inputClass} data-testid="follow-ups-max">
              {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </Field>
        </div>
      )}
      <p className="text-xs text-muted">{t("fuHint")}</p>
      {f.on && f.due_now > 0 && <p className="text-xs" data-testid="follow-ups-due">{t("fuDue", { n: f.due_now })}</p>}
      {f.on && s.mode === "off" && <p className="text-xs text-warn">{t("fuEmailOff")}</p>}
      {canManage && dirty && (
        <div>
          <Button variant="primary" disabled={busy || days < 1 || days > 30} onClick={() => void save()} data-testid="follow-ups-save">{t("save")}</Button>
        </div>
      )}
      {error && <p role="alert" className="text-danger">{error}</p>}
    </div>
  );
}
