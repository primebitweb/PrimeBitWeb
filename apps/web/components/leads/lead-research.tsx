"use client";

/** Lead Generation Center foundation (Phase 11b.1) on the lead page: score with reasons, findings with their
 *  basis, duplicate and do-not-contact banners, and deleting with "never contact again". */
import Link from "next/link";
import { useCallback, useState } from "react";
import { Badge, Button, ConfirmDialog, Dialog, Field, inputClass, Skeleton, useApiErrorText } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  addLeadFinding,
  analyzeLead,
  deleteLeadFinding,
  findingsFromResearch,
  FINDING_AREAS,
  FINDING_BASES,
  type FindingArea,
  type FindingBasis,
  LEAD_PRIORITIES,
  type LeadDetail,
  type LeadFinding,
  type LeadPriority,
  listLeadFindings,
  mergeLead,
  type ScoreReason,
  setLeadScore,
} from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

export const basisTone = (b: FindingBasis) =>
  (b === "verified" ? "accent" : b === "ai_assessment" ? "primary" : b === "estimate" ? "warn" : "neutral") as "accent" | "primary" | "warn" | "neutral";

export function BasisBadge({ basis }: { basis: FindingBasis }) {
  const { td } = usePrefs();
  return <Badge tone={basisTone(basis)}>{td(`fbasis_${basis}`, basis)}</Badge>;
}

/** Red banner (do not contact) and amber banner (looks like the same company, with Merge). */
export function LeadBanners({ lead, canManage, onMerged }: { lead: LeadDetail; canManage: boolean; onMerged: (l: LeadDetail) => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [merging, setMerging] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function merge() {
    if (!merging) return;
    setBusy(true);
    setError(null);
    try {
      onMerged(await mergeLead(lead.id, merging.id));
      setMerging(null);
    } catch (err) {
      setError(errorText(err));
      setMerging(null);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {lead.do_not_contact.length > 0 && (
        <div className="mb-4 border border-danger bg-danger-soft p-3 text-sm" role="alert" data-testid="lead-dnc">
          <p className="font-semibold text-danger">{t("ldDncBanner")}</p>
          <ul className="mt-1 grid gap-0.5">
            {lead.do_not_contact.map((d) => (
              <li key={d.id}>
                {td(`dncKind_${d.kind}`, d.kind)}: <bdi dir="ltr">{d.value}</bdi>
                {d.reason && <span className="text-muted"> — <bdi dir="auto">{d.reason}</bdi></span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {lead.duplicates.length > 0 && (
        <div className="mb-4 border border-warn bg-warn-soft p-3 text-sm" data-testid="lead-duplicates">
          <p className="font-semibold">{t("ldDupBanner")}</p>
          <ul className="mt-1 grid gap-1">
            {lead.duplicates.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-2">
                <Link href={`/leads/${d.id}`} className="font-semibold text-primary hover:underline" dir="auto">{d.name}</Link>
                <span className="text-xs text-muted">{d.matched.map((m) => td(`ldMatched_${m}`, m)).join("، ")}</span>
                {canManage && (
                  <Button onClick={() => setMerging({ id: d.id, name: d.name })} disabled={busy} data-testid="lead-merge">{t("ldMergeHere")}</Button>
                )}
              </li>
            ))}
          </ul>
          {error && <p role="alert" className="mt-2 text-danger">{error}</p>}
        </div>
      )}
      <ConfirmDialog
        open={merging !== null}
        title={t("ldMergeHere")}
        message={t("ldMergeConfirm", { other: merging?.name ?? "", name: lead.name })}
        confirmLabel={t("ldMergeHere")}
        busy={busy}
        onConfirm={() => void merge()}
        onClose={() => setMerging(null)}
      />
    </>
  );
}

type Row = { factor: string; points: string; basis: FindingBasis; note: string };

/** Score = the sum of its reasons; each reason says what it rests on. */
export function ScoreCard({ lead, canManage, onSaved }: { lead: LeadDetail; canManage: boolean; onSaved: () => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [editing, setEditing] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [priority, setPriority] = useState<LeadPriority>(lead.priority);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const total = rows.reduce((n, r) => n + (Number.parseInt(r.points, 10) || 0), 0);
  const open = () => {
    setRows(lead.score_reasons.length ? lead.score_reasons.map((r) => ({ factor: r.factor, points: String(r.points), basis: r.basis, note: r.note ?? "" })) : [{ factor: "", points: "", basis: "verified", note: "" }]);
    setPriority(lead.priority);
    setError(null);
    setEditing(true);
  };
  const suggested = lead.analysis?.suggested;
  const fillFromAnalysis = () => {
    if (!suggested?.reasons.length) return;
    setRows(suggested.reasons.map((r) => ({ factor: r.factor, points: String(r.points), basis: r.basis, note: r.note ?? "" })));
    setPriority(lead.priority);
    setError(null);
    setEditing(true);
  };
  const setRow = (i: number, k: keyof Row, v: string) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  async function save(clear = false) {
    setBusy(true);
    setError(null);
    try {
      const reasons: ScoreReason[] = clear
        ? []
        : rows.filter((r) => r.factor.trim()).map((r) => ({ factor: r.factor.trim(), points: Number.parseInt(r.points, 10) || 0, basis: r.basis, note: r.note.trim() || null }));
      await setLeadScore(lead.id, { reasons, priority });
      setEditing(false);
      onSaved();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="border border-border bg-surface p-4" aria-labelledby="score-title" data-testid="lead-score">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="score-title" className="font-semibold">{t("scTitle")}</h2>
        {canManage && !editing && (
          <span className="flex flex-wrap gap-2">
            {suggested && suggested.score !== null && suggested.reasons.length > 0 && (
              <Button onClick={fillFromAnalysis} data-testid="score-from-analysis">{t("scFromAnalysis", { score: suggested.score })}</Button>
            )}
            <Button onClick={open} data-testid="score-edit">{t("scEdit")}</Button>
          </span>
        )}
      </div>
      {!editing && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            {lead.score !== null ? (
              <span className="text-3xl font-bold tabular-nums" data-testid="score-value">{lead.score}</span>
            ) : (
              <span className="text-sm text-muted">{t("scEmpty")}</span>
            )}
            <Badge tone={lead.priority === "high" ? "danger" : "neutral"}>{td(`lprio_${lead.priority}`, lead.priority)}</Badge>
          </div>
          {lead.score_reasons.length > 0 && (
            <ul className="mt-3 grid gap-2 text-sm" data-testid="score-reasons">
              {lead.score_reasons.map((r, i) => (
                <li key={i} className="flex flex-wrap items-start gap-2 border-b border-border pb-2 last:border-0">
                  <span className={`w-12 shrink-0 font-semibold tabular-nums ${r.points < 0 ? "text-danger" : "text-accent"}`} dir="ltr">{r.points > 0 ? `+${r.points}` : r.points}</span>
                  <span className="min-w-0 flex-1">
                    <span dir="auto" className="font-semibold">{r.factor}</span> <BasisBadge basis={r.basis} />
                    {r.note && <span className="block text-xs text-muted" dir="auto">{r.note}</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {lead.scored_at && lead.scored_by && <p className="mt-2 text-xs text-muted">{t("scBy", { who: lead.scored_by, when: formatDateTime(lang, lead.scored_at) })}</p>}
        </>
      )}
      {editing && (
        <div className="grid gap-3" data-testid="score-form">
          {rows.map((r, i) => (
            <div key={i} className="grid gap-2 border-b border-border pb-3 sm:grid-cols-[1fr_5rem_9rem_auto]">
              <input aria-label={t("scFactor")} placeholder={t("scFactor")} dir="auto" maxLength={120} value={r.factor} onChange={(e) => setRow(i, "factor", e.target.value)} className={inputClass} data-testid="score-factor" />
              <input aria-label={t("scPoints")} placeholder={t("scPoints")} inputMode="numeric" dir="ltr" value={r.points} onChange={(e) => setRow(i, "points", e.target.value.replace(/[^\d-]/g, "").slice(0, 4))} className={`${inputClass} tabular-nums`} data-testid="score-points" />
              <select aria-label={t("fdBasis")} value={r.basis} onChange={(e) => setRow(i, "basis", e.target.value)} className={inputClass}>
                {FINDING_BASES.map((b) => <option key={b} value={b}>{td(`fbasis_${b}`, b)}</option>)}
              </select>
              <Button onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))} aria-label="×">×</Button>
              <input aria-label={t("scNote")} placeholder={t("scNote")} dir="auto" maxLength={300} value={r.note} onChange={(e) => setRow(i, "note", e.target.value)} className={`${inputClass} sm:col-span-4`} />
            </div>
          ))}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button onClick={() => setRows((rs) => [...rs, { factor: "", points: "", basis: "verified", note: "" }])} disabled={rows.length >= 12}>{t("scAddReason")}</Button>
            <span className={`font-semibold tabular-nums ${total < 0 || total > 100 ? "text-danger" : ""}`} data-testid="score-total">{t("scTotal", { total })}</span>
          </div>
          {(total < 0 || total > 100) && <p className="text-xs text-danger">{t("scOutOfRange")}</p>}
          <Field label={t("ldPriority")}>
            <select value={priority} onChange={(e) => setPriority(e.target.value as LeadPriority)} className={inputClass} data-testid="score-priority">
              {LEAD_PRIORITIES.map((p) => <option key={p} value={p}>{td(`lprio_${p}`, p)}</option>)}
            </select>
          </Field>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            {lead.score !== null && <Button className="text-danger" onClick={() => void save(true)} disabled={busy}>{t("scClear")}</Button>}
            <Button onClick={() => setEditing(false)}>{t("cancel")}</Button>
            <Button variant="primary" onClick={() => void save()} disabled={busy || total < 0 || total > 100} data-testid="score-save">{t("save")}</Button>
          </div>
        </div>
      )}
    </section>
  );
}

/** Findings: what we know, grouped by area, each with its basis and source. */
export function FindingsCard({ lead, canManage, onChanged }: { lead: LeadDetail; canManage: boolean; onChanged: () => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const load = useCallback(() => listLeadFindings(lead.id), [lead.id]);
  const { state, reload } = useApi(load);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<{ area: FindingArea; basis: FindingBasis; statement: string; source_url: string }>({ area: "wordpress", basis: "verified", statement: "", source_url: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<LeadFinding | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  async function fromOmar() {
    setBusy(true);
    setNote(null);
    try {
      const r = await findingsFromResearch(lead.id);
      setNote({ ok: true, text: t("fdFromOmarDone", { added: r.added, task: r.task }) });
      void reload();
      onChanged();
    } catch (err) {
      setNote({ ok: false, text: err instanceof Error && "code" in err && (err as { code?: string }).code === "no_research" ? t("fdFromOmarNone") : errorText(err) });
    } finally {
      setBusy(false);
    }
  }
  const needsSource = form.basis === "verified" && !form.source_url.trim();
  async function add() {
    setBusy(true);
    setError(null);
    try {
      await addLeadFinding(lead.id, { area: form.area, basis: form.basis, statement: form.statement.trim(), source_url: form.source_url.trim() || null });
      setForm((f) => ({ ...f, statement: "", source_url: "" }));
      setAdding(false);
      void reload();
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
      await deleteLeadFinding(lead.id, removing.id);
      setRemoving(null);
      void reload();
      onChanged();
    } catch (err) {
      setError(errorText(err));
      setRemoving(null);
    } finally {
      setBusy(false);
    }
  }
  const items = state.kind === "ready" ? state.data : [];
  const areas = FINDING_AREAS.filter((a) => items.some((i) => i.area === a));
  return (
    <section className="border border-border bg-surface p-4" aria-labelledby="findings-title" data-testid="lead-findings">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="findings-title" className="font-semibold">{t("fdTitle")}</h2>
        {canManage && !adding && (
          <span className="flex flex-wrap gap-2">
            <Button onClick={() => void fromOmar()} disabled={busy} data-testid="finding-from-omar">{t("fdFromOmar")}</Button>
            <Button onClick={() => setAdding(true)} data-testid="finding-add">{t("fdAdd")}</Button>
          </span>
        )}
      </div>
      {note && <p role={note.ok ? "status" : "alert"} className={`mb-3 text-sm ${note.ok ? "text-accent" : "text-danger"}`} data-testid="finding-note">{note.text}</p>}
      {state.kind === "loading" && <Skeleton className="h-16 w-full" />}
      {state.kind === "ready" && items.length === 0 && !adding && <p className="text-sm text-muted">{t("fdEmpty")}</p>}
      {areas.map((a) => (
        <div key={a} className="mb-3">
          <p className="label mb-1">{td(`farea_${a}`, a)}</p>
          <ul className="grid gap-2 text-sm">
            {items.filter((i) => i.area === a).map((f) => (
              <li key={f.id} className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-2 last:border-0" data-testid="finding">
                <span className="min-w-0 flex-1">
                  <BasisBadge basis={f.basis} /> {f.check_key?.startsWith("site.") && <Badge>{t("fdAuto")}</Badge>}{" "}
                  <span dir="auto" className="whitespace-pre-line">{f.statement}</span>
                  <span className="mt-0.5 block text-xs text-muted">
                    {f.source_url && (
                      <a href={f.source_url} target="_blank" rel="noopener noreferrer" dir="ltr" className="text-primary hover:underline">{f.source_url.replace(/^https?:\/\//, "").slice(0, 60)}</a>
                    )}
                    {f.source_url && " · "}
                    <bdi>{formatDateTime(lang, f.collected_at)}</bdi>
                    {(f.agent || f.created_by) && <> · {t("fdBy", { who: f.agent ? (lang === "ar" && f.agent.name_ar) || f.agent.name : f.created_by!.full_name })}</>}
                  </span>
                </span>
                {canManage && <Button onClick={() => setRemoving(f)} className="text-danger" aria-label={t("puRemove")}>×</Button>}
              </li>
            ))}
          </ul>
        </div>
      ))}
      {adding && (
        <div className="grid gap-3 border-t border-border pt-3" data-testid="finding-form">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("fdArea")}>
              <select value={form.area} onChange={(e) => setForm((f) => ({ ...f, area: e.target.value as FindingArea }))} className={inputClass} data-testid="finding-area">
                {FINDING_AREAS.map((a) => <option key={a} value={a}>{td(`farea_${a}`, a)}</option>)}
              </select>
            </Field>
            <Field label={t("fdBasis")}>
              <select value={form.basis} onChange={(e) => setForm((f) => ({ ...f, basis: e.target.value as FindingBasis }))} className={inputClass} data-testid="finding-basis">
                {FINDING_BASES.map((b) => <option key={b} value={b}>{td(`fbasis_${b}`, b)}</option>)}
              </select>
            </Field>
          </div>
          <Field label={t("fdStatement")}>
            <textarea dir="auto" rows={2} maxLength={2000} value={form.statement} onChange={(e) => setForm((f) => ({ ...f, statement: e.target.value }))} className={`${inputClass} !h-auto py-2`} data-testid="finding-statement" />
          </Field>
          <Field label={t("fdSource")} hint={t("fdSourceHint")}>
            <input dir="ltr" maxLength={500} placeholder="https://" value={form.source_url} onChange={(e) => setForm((f) => ({ ...f, source_url: e.target.value }))} className={`${inputClass}${needsSource ? " !border-warn" : ""}`} data-testid="finding-source" />
          </Field>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setAdding(false)}>{t("cancel")}</Button>
            <Button variant="primary" onClick={() => void add()} disabled={busy || !form.statement.trim() || needsSource} data-testid="finding-save">{t("save")}</Button>
          </div>
        </div>
      )}
      <ConfirmDialog
        open={removing !== null}
        title={t("puRemove")}
        message={removing?.statement ?? ""}
        confirmLabel={t("puRemove")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setRemoving(null)}
      />
    </section>
  );
}

/** Delete, optionally keeping its email / phone / website on the do-not-contact list. */
export function DeleteLeadDialog({ lead, open, busy, onClose, onConfirm }: { lead: LeadDetail; open: boolean; busy: boolean; onClose: () => void; onConfirm: (dnc: { reason: string } | undefined) => void }) {
  const { t } = usePrefs();
  const [dnc, setDnc] = useState(false);
  const [reason, setReason] = useState("");
  const canList = Boolean(lead.email || lead.phone || lead.domain);
  return (
    <Dialog title={t("ldDelete")} open={open} onClose={onClose} testId="lead-delete-dialog">
      <div className="grid gap-4">
        <p className="text-sm">{t("ldDeleteConfirm", { name: lead.name })}</p>
        {canList && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={dnc} onChange={(e) => setDnc(e.target.checked)} className="mt-1" data-testid="delete-dnc" />
            {t("ldDeleteDnc")}
          </label>
        )}
        {dnc && (
          <Field label={t("ldDeleteDncReason")}>
            <input dir="auto" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} data-testid="delete-dnc-reason" />
          </Field>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t("cancel")}</Button>
          <Button variant="primary" className="!bg-danger !text-white hover:!opacity-90" disabled={busy} onClick={() => onConfirm(dnc ? { reason: reason.trim() } : undefined)} data-testid="delete-confirm">{t("ldDelete")}</Button>
        </div>
      </div>
    </Dialog>
  );
}

/** Website analysis: measured facts (no AI), the last result at a glance, and running it again. */
export function AnalysisCard({ lead, canManage, onDone }: { lead: LeadDetail; canManage: boolean; onDone: (l: LeadDetail) => void }) {
  const { t, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const a = lead.analysis?.summary;
  async function run() {
    setBusy(true);
    setError(null);
    try {
      onDone(await analyzeLead(lead.id));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  const yesNo = (v: boolean | null | undefined) => (v === undefined || v === null ? t("anUnknown") : v ? t("anYes") : t("anNo"));
  const platform = a
    ? [a.woocommerce ? "WooCommerce" : null, a.wordpress ? `WordPress${a.wordpress_version ? ` ${a.wordpress_version}` : ""}` : null, ...(a.platforms ?? [])].filter(Boolean).join(" · ") || t("anUnknown")
    : "";
  return (
    <section className="border border-border bg-surface p-4" aria-labelledby="analysis-title" data-testid="lead-analysis">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 id="analysis-title" className="font-semibold">{t("anTitle")}</h2>
        {canManage && lead.website && (
          <Button variant={a ? "secondary" : "primary"} onClick={() => void run()} disabled={busy} data-testid="analysis-run">
            {busy ? t("anRunning") : a ? t("anAgain") : t("anRun")}
          </Button>
        )}
      </div>
      <p className="text-xs text-muted">{t("anHint")}</p>
      {!lead.website && <p className="mt-2 text-sm text-muted">{t("anNoWebsite")}</p>}
      {error && <p role="alert" className="mt-2 text-sm text-danger" data-testid="analysis-error">{error}</p>}
      {a && lead.analyzed_at && (
        <div className="mt-3 grid gap-3 text-sm" data-testid="analysis-summary">
          <p className="text-xs text-muted">{t("anLast", { when: formatDateTime(lang, lead.analyzed_at) })}</p>
          {!a.reachable ? (
            <p className="text-danger">{t("anUnreachable")}</p>
          ) : (
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5">
              <dt className="text-muted">HTTPS</dt>
              <dd>{yesNo(a.https)}{a.https && a.http_redirects_to_https === false ? ` (${t("anNo")} http → https)` : ""}</dd>
              <dt className="text-muted">{t("anPlatform")}</dt>
              <dd><bdi dir="ltr">{platform}</bdi></dd>
              <dt className="text-muted">{t("anSpeed")}</dt>
              <dd><bdi dir="ltr" className="tabular-nums">{a.home_ms ?? "—"} ms · {a.home_kb ?? "—"} KB</bdi></dd>
              <dt className="text-muted">{t("anMobile")}</dt>
              <dd>{yesNo(a.viewport)}</dd>
              <dt className="text-muted">{t("anSeo")}</dt>
              <dd>{a.seo_missing && a.seo_missing.length ? <span dir="auto">{a.seo_missing.join("، ")}</span> : t("anOk")}</dd>
              <dt className="text-muted">{t("anFooter")}</dt>
              <dd>{a.copyright_year ?? "—"}</dd>
              <dt className="text-muted">{t("anContact")}</dt>
              <dd dir="auto">{a.contact && a.contact.length ? a.contact.join("، ") : t("anNone")}</dd>
            </dl>
          )}
          {lead.analysis?.suggested.score !== null && lead.analysis?.suggested.score !== undefined && (
            <p className="font-semibold" data-testid="analysis-suggested">{t("anSuggested", { score: lead.analysis.suggested.score })}</p>
          )}
        </div>
      )}
    </section>
  );
}
