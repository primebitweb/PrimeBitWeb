"use client";

import { RecordMessages } from "@/components/messages/messages";
import { QuotationsCard } from "@/components/quotations/quotations-card";
import { InvoicesCard } from "@/components/invoices/invoices-card";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { FollowUpChip, fromLocalInput, LeadForm, PriorityBadge, stageTone, toLocalInput } from "@/components/leads/lead-form";
import { AnalysisCard, DeleteLeadDialog, FindingsCard, LeadBanners, ScoreCard } from "@/components/leads/lead-research";
import { IconChevron } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, Field, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  ACTIVITY_KINDS,
  type ActivityKind,
  addLeadActivity,
  ApiError,
  type AuditEntry,
  convertLead,
  deleteLead,
  deleteLeadActivity,
  getAuditPage,
  getLead,
  type LeadActivity,
  type LeadDetail as Lead,
  type LeadStage,
  listLeadActivities,
  OPEN_STAGES,
  updateLead,
} from "@/lib/api";
import { formatDateTime, formatMoney, formatShortDateTime } from "@/lib/i18n";
import { formatPhone, whatsappLink } from "@/lib/phone";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const HISTORY_SHOWN = 6;
const dash = <span className="text-muted">—</span>;

function Row({ label, children, testId }: { label: string; children: React.ReactNode; testId?: string }) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="mt-1 break-words" data-testid={testId}>
        {children}
      </dd>
    </div>
  );
}

function History({ lead, version }: { lead: Lead; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "lead.", { type: "lead", id: lead.id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [lead.id, version, session]);
  if (!session.can("audit.read")) return null;
  const field = (f: string) => td(`cfield_${f}`, td(`field_${f}`, f));
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-20 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("deptNoHistory")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="lead-history">
          {(all ? items : items.slice(0, HISTORY_SHOWN)).map((e) => {
            const changes = (e.details.changes ?? {}) as Record<string, unknown[]>;
            const stage = changes.stage as string[] | undefined;
            return (
              <li key={e.id} className="py-2.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold">{td(`act_${e.action}`, e.action)}</span>
                  <span className="text-xs text-muted">
                    <bdi>{e.actor_label}</bdi> · <bdi>{formatDateTime(lang, e.occurred_at)}</bdi>
                  </span>
                </div>
                {stage ? (
                  <p className="mt-1 text-xs text-muted">
                    {td(`lstage_${stage[0]}`, stage[0])} {lang === "ar" ? "←" : "→"} {td(`lstage_${stage[1]}`, stage[1])}
                  </p>
                ) : e.action.startsWith("lead.activity") ? (
                  <p className="mt-1 text-xs text-muted">{td(`akind_${String(e.details.kind)}`, String(e.details.kind))}</p>
                ) : (
                  Object.keys(changes).length > 0 && (
                    <p className="mt-1 text-xs text-muted">
                      {t("changed")}: {Object.keys(changes).map(field).join(lang === "ar" ? "، " : ", ")}
                    </p>
                  )
                )}
              </li>
            );
          })}
        </ul>
      )}
      {items && items.length > HISTORY_SHOWN && (
        <button type="button" onClick={() => setAll((v) => !v)} className="mt-2 text-sm font-semibold text-primary hover:underline" data-testid="history-more">
          {all ? t("showLess") : t("showMore")}
        </button>
      )}
    </Card>
  );
}

function FollowUp({ lead, canManage, onSaved }: { lead: Lead; canManage: boolean; onSaved: (l: Lead) => void }) {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const closed = lead.stage === "won" || lead.stage === "lost";
  const [editing, setEditing] = useState(false);
  const [when, setWhen] = useState(toLocalInput(lead.next_follow_up_at));
  const [note, setNote] = useState(lead.next_follow_up_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const quick = (days: number, hour = 10) => {
    const d = new Date();
    d.setDate(d.getDate() + days);
    d.setHours(hour, 0, 0, 0);
    setWhen(toLocalInput(d.toISOString()));
  };

  async function save(clear = false) {
    setBusy(true);
    setError(null);
    try {
      const saved = await updateLead(lead.id, clear ? { next_follow_up_at: null, next_follow_up_note: null } : { next_follow_up_at: fromLocalInput(when), next_follow_up_note: note.trim() || null });
      setEditing(false);
      onSaved(saved);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("ldFollowUp")} id="fu-title">
      {!editing && (
        <div data-testid="lead-follow-up">
          {lead.next_follow_up_at ? (
            <>
              <FollowUpChip iso={lead.next_follow_up_at} testId="lead-follow-up-date" />
              {lead.next_follow_up_note && (
                <p className="mt-2 text-sm" dir="auto">
                  {lead.next_follow_up_note}
                </p>
              )}
            </>
          ) : (
            <p className="text-sm text-muted">{closed ? t("ldFollowUpClosed") : t("ldFollowUpNone")}</p>
          )}
          {canManage && !closed && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                onClick={() => {
                  setWhen(toLocalInput(lead.next_follow_up_at));
                  setNote(lead.next_follow_up_note ?? "");
                  setEditing(true);
                }}
                data-testid="follow-up-edit"
              >
                {lead.next_follow_up_at ? t("ldChangeFollowUp") : t("ldSetFollowUp")}
              </Button>
              {lead.next_follow_up_at && (
                <Button onClick={() => void save(true)} disabled={busy} data-testid="follow-up-clear">
                  {t("ldClearFollowUp")}
                </Button>
              )}
            </div>
          )}
        </div>
      )}
      {editing && (
        <form
          className="grid gap-3"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void save();
          }}
          data-testid="follow-up-form"
        >
          <div className="flex flex-wrap gap-1.5">
            <Button onClick={() => quick(1)}>{t("ldTomorrow")}</Button>
            <Button onClick={() => quick(3)}>{t("ldIn3Days")}</Button>
            <Button onClick={() => quick(7)}>{t("ldNextWeek")}</Button>
          </div>
          <Field label={t("ldFollowUpWhen")}>
            <input type="datetime-local" name="follow_up_at" dir="ltr" required value={when} onChange={(e) => setWhen(e.target.value)} className={inputClass} />
          </Field>
          <Field label={t("ldFollowUpNote")}>
            <input name="follow_up_note" dir="auto" maxLength={300} placeholder={t("ldFollowUpNotePlaceholder")} value={note} onChange={(e) => setNote(e.target.value)} className={inputClass} />
          </Field>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setEditing(false)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" disabled={busy || !when} data-testid="follow-up-save">
              {busy ? t("saving") : t("save")}
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}

function Activities({ lead, canManage, onChanged }: { lead: Lead; canManage: boolean; onChanged: () => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [items, setItems] = useState<LeadActivity[] | null>(null);
  const [kind, setKind] = useState<ActivityKind>("call");
  const [body, setBody] = useState("");
  const [when, setWhen] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<LeadActivity | null>(null);

  const load = useCallback(() => {
    listLeadActivities(lead.id)
      .then(setItems)
      .catch(() => setItems([]));
  }, [lead.id]);
  useEffect(load, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addLeadActivity(lead.id, { kind, body: body.trim(), ...(when ? { occurred_at: fromLocalInput(when)! } : {}) });
      setBody("");
      setWhen("");
      load();
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!removing) return;
    setBusy(true);
    try {
      await deleteLeadActivity(lead.id, removing.id);
      load();
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRemoving(null);
      setBusy(false);
    }
  }

  return (
    <Card title={t("ldActivities")} id="act-title">
      <p className="-mt-2 mb-4 text-xs text-muted">{t("ldActivitiesHint")}</p>
      {canManage && (
        <form onSubmit={add} className="mb-4 grid gap-3 border border-border bg-surface-2 p-3" data-testid="activity-form">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("ldActivities")}>
            {ACTIVITY_KINDS.map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={kind === k}
                onClick={() => setKind(k)}
                className={`h-8 border px-3 text-xs font-semibold ${kind === k ? "border-primary bg-primary text-white" : "border-border bg-surface hover:bg-surface-2"}`}
                data-testid={`activity-kind-${k}`}
              >
                {td(`akind_${k}`, k)}
              </button>
            ))}
          </div>
          <textarea
            name="activity_body"
            dir="auto"
            rows={2}
            maxLength={5000}
            aria-label={t("ldActivityText")}
            placeholder={t("ldActivityText")}
            value={body}
            onChange={(e) => {
              setBody(e.target.value);
              setError(null);
            }}
            className={`${inputClass} h-auto py-2`}
          />
          <div className="flex flex-wrap items-end justify-between gap-3">
            <label className="grid gap-1 text-xs text-muted">
              {t("ldActivityWhen")}
              <input type="datetime-local" name="activity_when" dir="ltr" value={when} max={toLocalInput(new Date().toISOString())} onChange={(e) => setWhen(e.target.value)} className={`${inputClass} h-9`} />
            </label>
            <Button type="submit" variant="primary" disabled={busy || !body.trim()} data-testid="activity-add">
              {t("ldAddActivity")}
            </Button>
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger" data-testid="activity-error">
              {error}
            </p>
          )}
        </form>
      )}
      {items === null && <Skeleton className="h-16 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("ldNoActivities")}</p>}
      {items && items.length > 0 && (
        <ol className="grid gap-3" data-testid="activity-list">
          {items.map((a) => (
            <li key={a.id} className="border-s-2 border-mint ps-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="flex items-center gap-2">
                  <Badge tone="primary">{td(`akind_${a.kind}`, a.kind)}</Badge>
                  <bdi className="text-muted tabular-nums">{formatShortDateTime(lang, a.occurred_at)}</bdi>
                  {a.created_by && <span className="text-muted">· {a.created_by.full_name}</span>}
                </span>
                {canManage && (
                  <button type="button" onClick={() => setRemoving(a)} className="text-xs text-muted hover:text-danger" data-testid="activity-delete">
                    {t("ldDeleteActivity")}
                  </button>
                )}
              </div>
              <p className="mt-1 whitespace-pre-line text-sm" dir="auto">
                {a.body}
              </p>
            </li>
          ))}
        </ol>
      )}
      <ConfirmDialog
        open={removing !== null}
        title={t("ldDeleteActivity")}
        message={t("ldDeleteActivityConfirm")}
        confirmLabel={t("ldDeleteActivity")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setRemoving(null)}
      />
    </Card>
  );
}

function ConvertDialog({ lead, open, onClose, onDone }: { lead: Lead; open: boolean; onClose: () => void; onDone: (l: Lead) => void }) {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existing, setExisting] = useState<{ id: string; name: string; what: string } | null>(null);

  async function run(clientId?: string) {
    setBusy(true);
    setError(null);
    try {
      onDone(await convertLead(lead.id, clientId));
    } catch (err) {
      const client = err instanceof ApiError ? (err.detail?.client as { id: string; name: string } | undefined) : undefined;
      if (client && err instanceof ApiError) setExisting({ ...client, what: t(err.code === "email_taken" ? "clEmail" : "cfield_name") });
      else setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      title={t("ldConvertTitle")}
      open={open}
      onClose={() => {
        setExisting(null);
        setError(null);
        onClose();
      }}
      testId="convert-dialog"
    >
      <div className="grid gap-4 text-sm">
        {!existing ? <p>{t("ldConvertText")}</p> : <p data-testid="convert-existing">{t("ldConvertExisting", { name: existing.name, what: existing.what })}</p>}
        {error && (
          <p role="alert" className="bg-danger-soft p-3 text-danger">
            {error}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={onClose}>{t("cancel")}</Button>
          {existing ? (
            <Button variant="primary" disabled={busy} onClick={() => void run(existing.id)} data-testid="convert-link">
              {t("ldConvertLink", { name: existing.name })}
            </Button>
          ) : (
            <Button variant="primary" disabled={busy} onClick={() => void run()} data-testid="convert-confirm">
              {t("ldConvertCreate")}
            </Button>
          )}
        </div>
      </div>
    </Dialog>
  );
}

export function LeadDetail({ leadId }: { leadId: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const load = useCallback(() => getLead(leadId), [leadId]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [dialog, setDialog] = useState<"edit" | "delete" | "lost" | "convert" | null>(null);
  const [lostReason, setLostReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const canManage = session.can("leads.manage");
  const canConvert = canManage && session.can("clients.manage");

  const back = (
    <Link href="/leads" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("ldBack")}
    </Link>
  );
  if (state.kind === "loading")
    return (
      <>
        <div>{back}</div>
        <Skeleton className="h-96 w-full" />
      </>
    );
  if (state.kind === "error")
    return (
      <>
        <div>{back}</div>
        <ErrorBox message={state.status === 404 ? t("ldNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const l = state.data;
  const saved = (next: Lead) => {
    setData(next);
    setVersion((v) => v + 1);
  };
  const bump = () => {
    setVersion((v) => v + 1);
    void getLead(l.id).then(setData).catch(() => undefined);
  };

  async function setStage(stage: LeadStage, lost_reason?: string) {
    setBusy(true);
    setActionError(null);
    try {
      saved(await updateLead(l.id, lost_reason ? { stage, lost_reason } : { stage }));
      setDialog(null);
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove(dnc?: { reason: string }) {
    setBusy(true);
    try {
      await deleteLead(l.id, dnc);
      router.replace("/leads");
    } catch (err) {
      setDialog(null);
      setActionError(errorText(err));
      setBusy(false);
    }
  }

  const location = [l.city, l.country].filter(Boolean).join(lang === "ar" ? "، " : ", ");

  return (
    <>
      <div>{back}</div>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span dir="auto" data-testid="lead-name">
              {l.name}
            </span>
            <span data-testid="lead-stage">
              <Badge tone={stageTone(l.stage)}>{td(`lstage_${l.stage}`, l.stage)}</Badge>
            </span>
            <PriorityBadge priority={l.priority} />
            {l.score !== null && <Badge tone="primary">{t("ldScore")} {l.score}</Badge>}
          </span>
        }
        subtitle={l.service ?? undefined}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setDialog("edit")} data-testid="lead-edit">
                {t("ldEdit")}
              </Button>
              <Button onClick={() => setDialog("delete")} className="text-danger" data-testid="lead-delete">
                {t("ldDelete")}
              </Button>
            </div>
          )
        }
      />
      {actionError && (
        <div className="mb-4">
          <ErrorBox message={actionError} />
        </div>
      )}
      {l.converted_client && (
        <p className="mb-4 flex flex-wrap items-center gap-2 border border-accent bg-accent-soft p-3 text-sm" data-testid="lead-converted">
          <Badge tone="accent">{t("ldConverted")}</Badge>
          <Link href={`/clients/${l.converted_client.id}`} className="font-semibold text-primary hover:underline" dir="auto">
            {l.converted_client.name}
          </Link>
        </p>
      )}
      {!l.converted_client && l.converted_at && (
        <p className="mb-4 border border-border bg-surface-2 p-3 text-sm text-muted">{t("ldConvertedClientGone", { date: formatDateTime(lang, l.converted_at) })}</p>
      )}

      <LeadBanners lead={l} canManage={canManage} onMerged={saved} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="grid min-w-0 content-start gap-6">
          <Card title={t("ldStage")} id="stage-title">
            <div className="grid grid-cols-2 gap-1.5" role="group" aria-labelledby="stage-title" data-testid="lead-stage-control">
              {OPEN_STAGES.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={!canManage || busy || Boolean(l.converted_client)}
                  aria-pressed={l.stage === s}
                  onClick={() => void setStage(s)}
                  className={`h-9 border px-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${
                    l.stage === s ? "border-primary bg-primary text-white" : "border-border hover:bg-surface-2 disabled:opacity-50 disabled:hover:bg-transparent"
                  }`}
                  data-testid={`lstage-${s}`}
                >
                  {td(`lstage_${s}`, s)}
                </button>
              ))}
            </div>
            {l.stage === "lost" && l.lost_reason && (
              <div className="mt-3 border-s-2 border-danger ps-3 text-sm" data-testid="lead-lost-reason">
                <p className="label">{t("ldLostReason")}</p>
                <p className="mt-1" dir="auto">
                  {l.lost_reason}
                </p>
              </div>
            )}
            {canManage && !l.converted_client && (
              <div className="mt-3 grid gap-1.5">
                <Button variant="primary" disabled={!canConvert || busy} onClick={() => setDialog("convert")} data-testid="lead-convert">
                  {t("ldConvert")}
                </Button>
                {!canConvert && <p className="text-xs text-muted">{t("ldConvertNeedsClients")}</p>}
                {l.stage !== "lost" && l.stage !== "not_relevant" ? (
                  <>
                    <Button
                      className="text-danger"
                      disabled={busy}
                      onClick={() => {
                        setLostReason("");
                        setDialog("lost");
                      }}
                      data-testid="lead-mark-lost"
                    >
                      {t("ldMarkLost")}
                    </Button>
                    <Button disabled={busy} onClick={() => void setStage("not_relevant")} data-testid="lead-not-relevant">
                      {t("ldNotRelevant")}
                    </Button>
                  </>
                ) : (
                  <Button disabled={busy} onClick={() => void setStage("contacted")} data-testid="lead-reopen">
                    {t("ldReopen")}
                  </Button>
                )}
              </div>
            )}
          </Card>

          <FollowUp key={`${l.next_follow_up_at}|${l.stage}`} lead={l} canManage={canManage} onSaved={saved} />

          <QuotationsCard leadId={l.id} />
          <InvoicesCard leadId={l.id} />

          <Card title={t("ldContact")} id="contact-title">
            <dl className="grid gap-4 text-sm">
              <Row label={t("clContact")}>{l.contact_name ? <span dir="auto">{l.contact_name}</span> : dash}</Row>
              <Row label={t("clEmail")}>
                {l.email ? (
                  <a href={`mailto:${l.email}`} dir="ltr" className="text-primary hover:underline">
                    {l.email}
                  </a>
                ) : (
                  dash
                )}
              </Row>
              <Row label={t("clPhone")} testId="lead-phone">
                {l.phone ? (
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <a href={`tel:${l.phone}`} dir="ltr" className="text-primary hover:underline">
                      {formatPhone(l.phone)}
                    </a>
                    <a href={whatsappLink(l.phone)} target="_blank" rel="noopener noreferrer" className="text-xs font-semibold text-accent hover:underline">
                      {t("clWhatsapp")} ↗
                    </a>
                  </span>
                ) : (
                  dash
                )}
              </Row>
              <Row label={t("clWebsite")}>
                {l.website ? (
                  <a href={l.website} target="_blank" rel="noopener noreferrer" dir="ltr" className="text-primary hover:underline">
                    {l.website.replace(/^https?:\/\//, "")}
                  </a>
                ) : (
                  dash
                )}
              </Row>
            </dl>
          </Card>
        </div>

        <div className="grid min-w-0 content-start gap-6 lg:col-span-2">
          <Card title={t("ldDetails")} id="details-title">
            <dl className="grid gap-4 text-sm sm:grid-cols-2">
              <Row label={t("ldValue")} testId="lead-value">
                {l.estimated_value ? <bdi dir="ltr" className="font-semibold tabular-nums">{formatMoney(lang, l.estimated_value, l.currency)}</bdi> : dash}
              </Row>
              <Row label={t("clSource")}>{td(`csource_${l.source}`, l.source)}</Row>
              <Row label={t("clOwner")}>{l.owner?.full_name ?? dash}</Row>
              <Row label={t("clLocation")}>{location ? <span dir="auto">{location}</span> : dash}</Row>
              <Row label={t("clAdded")}>
                <bdi className="tabular-nums">{formatDateTime(lang, l.created_at)}</bdi>
              </Row>
              <Row label={t("clAddedBy")}>{l.created_by?.full_name ?? dash}</Row>
              <Row label={t("ldIndustry")}>{l.industry ? <span dir="auto">{l.industry}</span> : dash}</Row>
              <Row label={t("ldAssignedAgent")}>{l.assigned_agent ? (lang === "ar" && l.assigned_agent.name_ar) || l.assigned_agent.name : dash}</Row>
              <Row label={t("ldFoundUrl")}>
                {l.found_url ? (
                  <a href={l.found_url} target="_blank" rel="noopener noreferrer" dir="ltr" className="break-all text-primary hover:underline">
                    {l.found_url.replace(/^https?:\/\//, "").slice(0, 60)}
                  </a>
                ) : (
                  dash
                )}
              </Row>
              <Row label={t("ldFoundAt")}>{l.found_at ? <bdi className="tabular-nums">{formatDateTime(lang, l.found_at)}</bdi> : dash}</Row>
            </dl>
            {l.next_action && (
              <div className="mt-4 border-s-2 border-primary ps-3 text-sm" data-testid="lead-next-action">
                <p className="label">{t("ldNextAction")}</p>
                <p className="mt-1" dir="auto">{l.next_action}</p>
              </div>
            )}
            {l.notes && (
              <div className="mt-4 border-t border-border pt-4">
                <p className="label">{t("clNotes")}</p>
                <p className="mt-1 whitespace-pre-line text-sm" dir="auto" data-testid="lead-notes">
                  {l.notes}
                </p>
              </div>
            )}
          </Card>

          <AnalysisCard lead={l} canManage={canManage} onDone={saved} />
          <ScoreCard key={`${l.score}|${l.priority}|${l.scored_at}|${l.analyzed_at}`} lead={l} canManage={canManage} onSaved={bump} />
          <FindingsCard key={l.analyzed_at ?? "none"} lead={l} canManage={canManage} onChanged={bump} />
          <Activities lead={l} canManage={canManage} onChanged={bump} />
        </div>
      </div>

      <div className="mt-6">
        <RecordMessages target={{ lead_id: l.id }} kinds={["outreach", "follow_up", "support_reply"]} testId="lead-messages" />
      </div>

      <div className="mt-6">
        <History lead={l} version={version} />
      </div>

      <Dialog title={t("ldEdit")} open={dialog === "edit"} onClose={() => setDialog(null)} testId="lead-dialog" wide>
        <LeadForm
          initial={l}
          onCancel={() => setDialog(null)}
          onSaved={(n) => {
            setDialog(null);
            saved(n);
          }}
        />
      </Dialog>
      <Dialog title={t("ldMarkLost")} open={dialog === "lost"} onClose={() => setDialog(null)} testId="lost-dialog">
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void setStage("lost", lostReason.trim());
          }}
        >
          <Field label={t("ldLostReason")} hint={t("ldLostReasonHint")}>
            <textarea name="lost_reason" dir="auto" rows={3} maxLength={500} required value={lostReason} onChange={(e) => setLostReason(e.target.value)} className={`${inputClass} h-auto py-2`} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" disabled={busy || !lostReason.trim()} data-testid="lost-confirm">
              {t("ldMarkLost")}
            </Button>
          </div>
        </form>
      </Dialog>
      <ConvertDialog
        lead={l}
        open={dialog === "convert"}
        onClose={() => setDialog(null)}
        onDone={(n) => {
          setDialog(null);
          saved(n);
        }}
      />
      <DeleteLeadDialog lead={l} open={dialog === "delete"} busy={busy} onClose={() => setDialog(null)} onConfirm={(dnc) => void remove(dnc)} />
    </>
  );
}
