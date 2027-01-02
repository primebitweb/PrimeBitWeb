"use client";

/** Phase 13.1: lead campaigns — find new leads in open business data (Overture Maps) by city, goal and industry. */
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { IconChevron } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, Field, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  type CampaignGoal,
  type CampaignOptions,
  createCampaign,
  deleteCampaign,
  getCampaign,
  getCampaignOptions,
  type LeadCampaignDetail,
  listCampaigns,
  runCampaign,
  type ScanCounts,
  updateCampaign,
  writeMessages,
} from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const GOALS: CampaignGoal[] = ["no_website", "improve_website", "partners"];
const nm = (x: { name: string; name_ar: string | null }, lang: string) => (lang === "ar" && x.name_ar) || x.name;

function NewCampaign({ options, onCreated, onCancel }: { options: CampaignOptions; onCreated: (id: string) => void; onCancel: () => void }) {
  const { t, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [goal, setGoal] = useState<CampaignGoal>("no_website");
  const [city, setCity] = useState("mansoura");
  const [picked, setPicked] = useState<string[]>([]);
  const [name, setName] = useState("");
  const [requireContact, setRequireContact] = useState(true);
  const [analyze, setAnalyze] = useState(true);
  const [perRun, setPerRun] = useState(50);
  const [total, setTotal] = useState(300);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const groups = goal === "partners" ? options.partners : options.industries;
  const cityObj = options.cities.find((c) => c.key === city);
  const suggested = `${t(`goal_${goal}`)} · ${cityObj ? nm(cityObj, lang) : ""}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const c = await createCampaign({ name: name.trim() || suggested, goal, city, industries: picked, require_contact: requireContact,
        analyze_websites: analyze, per_run_limit: perRun, total_limit: total });
      onCreated(c.id);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="campaign-form">
      <fieldset className="grid gap-2">
        <legend className="label mb-1">{t("lcGoal")}</legend>
        {GOALS.map((g) => (
          <label key={g} className={`flex cursor-pointer items-start gap-2 border p-2 text-sm ${goal === g ? "border-primary" : "border-border"}`}>
            <input type="radio" name="goal" className="mt-1" checked={goal === g} onChange={() => { setGoal(g); setPicked([]); }} data-testid={`goal-${g}`} />
            <span>
              <span className="font-semibold">{t(`goal_${g}`)}</span>
              <span className="block text-xs text-muted">{t(`goalhint_${g}`)}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <Field label={t("lcCity")}>
        <select value={city} onChange={(e) => setCity(e.target.value)} className={inputClass} data-testid="campaign-city">
          {options.cities.map((c) => (
            <option key={c.key} value={c.key}>
              {nm(c, lang)} ({c.country === "EG" ? (lang === "ar" ? "مصر" : "Egypt") : lang === "ar" ? "السعودية" : "Saudi Arabia"})
            </option>
          ))}
        </select>
      </Field>
      <fieldset>
        <legend className="label mb-1">{goal === "partners" ? t("lcPartnerTypes") : t("lcIndustries")}</legend>
        <div className="flex flex-wrap gap-2" data-testid="campaign-industries">
          {groups.map((g) => {
            const on = picked.includes(g.key);
            return (
              <button key={g.key} type="button" aria-pressed={on} onClick={() => setPicked((p) => (on ? p.filter((x) => x !== g.key) : [...p, g.key]))}
                className={`rounded-md border px-2 py-1 text-sm ${on ? "border-primary bg-primary text-white" : "border-border"}`} data-testid={`industry-${g.key}`}>
                {nm(g, lang)}
              </button>
            );
          })}
        </div>
      </fieldset>
      <Field label={t("lcName")}>
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} placeholder={suggested} className={inputClass} dir="auto" data-testid="campaign-name" />
      </Field>
      <div className="grid gap-2 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={requireContact} onChange={(e) => setRequireContact(e.target.checked)} />
          {t("lcRequireContact")}
        </label>
        {goal === "improve_website" && (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={analyze} onChange={(e) => setAnalyze(e.target.checked)} data-testid="campaign-analyze" />
            {t("lcAnalyze")}
          </label>
        )}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label={t("lcPerRun")}>
          <input type="number" min={1} max={200} value={perRun} onChange={(e) => setPerRun(Number(e.target.value))} className={inputClass} />
        </Field>
        <Field label={t("lcTotal")}>
          <input type="number" min={1} max={2000} value={total} onChange={(e) => setTotal(Number(e.target.value))} className={inputClass} />
        </Field>
      </div>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid="campaign-create">{t("lcCreate")}</Button>
        <Button type="button" onClick={onCancel}>{t("cancel")}</Button>
      </div>
    </form>
  );
}

export function CampaignsPage() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const canManage = session.can("leads.manage");
  const { state } = useApi(listCampaigns);
  const opts = useApi(getCampaignOptions);
  const [creating, setCreating] = useState(false);

  return (
    <>
      <Link href="/leads" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
        <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
        {t("navLeads")}
      </Link>
      <PageHeader
        title={t("lcTitle")}
        subtitle={t("lcSubtitle")}
        action={canManage && opts.state.kind === "ready" ? <Button variant="primary" onClick={() => setCreating(true)} data-testid="campaign-new">+ {t("lcNew")}</Button> : undefined}
      />
      {opts.state.kind === "ready" && (
        <p className="mb-4 text-xs text-muted" data-testid="campaign-today">
          {t("lcToday", { n: opts.state.data.imported_today, max: opts.state.data.daily_limit })} · {t("lcSource", { name: opts.state.data.source.name, release: opts.state.data.source.release ?? (lang === "ar" ? "الأحدث" : "latest") })}
        </p>
      )}
      {state.kind === "loading" && <Skeleton className="h-40 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
      {state.kind === "ready" && (
        <Card>
          {state.data.length === 0 ? (
            <p className="text-sm text-muted">{t("lcEmpty")}</p>
          ) : (
            <ul className="divide-y divide-border" data-testid="campaign-list">
              {state.data.map((c) => (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <span className="min-w-0">
                    <Link href={`/leads/campaigns/${c.id}`} className="font-semibold hover:text-primary hover:underline" dir="auto">{c.name}</Link>
                    <span className="block text-xs text-muted">
                      <bdi className="font-mono">{c.code}</bdi> · {t(`goal_${c.goal}`)} · {lang === "ar" ? c.city_name_ar : c.city_name}
                    </span>
                  </span>
                  <span className="flex items-center gap-2 text-xs">
                    {!c.is_active && <Badge>{t("lcPaused")}</Badge>}
                    {c.job === "failed" && <Badge tone="danger">!</Badge>}
                    <span className="tabular-nums text-muted">{t("lcImported", { n: c.imported_count, total: c.total_limit })}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
      <Dialog title={t("lcNew")} open={creating} onClose={() => setCreating(false)} testId="campaign-dialog" wide>
        {opts.state.kind === "ready" && <NewCampaign options={opts.state.data} onCancel={() => setCreating(false)} onCreated={(id) => router.push(`/leads/campaigns/${id}`)} />}
      </Dialog>
    </>
  );
}

function CountsTable({ rows, names, testId }: { rows: Record<string, ScanCounts>; names: { key: string; name: string; name_ar: string }[]; testId: string }) {
  const { t, lang } = usePrefs();
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[480px] text-sm" data-testid={testId}>
        <thead>
          <tr className="label border-b border-border">
            <th className="py-2 text-start">{t("lcColIndustry")}</th>
            <th className="py-2 text-end">{t("lcColTotal")}</th>
            <th className="py-2 text-end">{t("lcColNoSite")}</th>
            <th className="py-2 text-end">{t("lcColSite")}</th>
            <th className="py-2 text-end">{t("lcColReachable")}</th>
          </tr>
        </thead>
        <tbody>
          {names.map((g) => {
            const r = rows[g.key];
            if (!r) return null;
            return (
              <tr key={g.key} className="border-b border-border last:border-0">
                <td className="py-1.5">{nm(g, lang)}</td>
                <td className="py-1.5 text-end tabular-nums">{r.total}</td>
                <td className="py-1.5 text-end tabular-nums font-semibold">{r.without_website}</td>
                <td className="py-1.5 text-end tabular-nums">{r.with_website}</td>
                <td className="py-1.5 text-end tabular-nums">{r.reachable}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function CampaignDetail({ id }: { id: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const canManage = session.can("leads.manage");
  const load = useCallback(() => getCampaign(id), [id]);
  const { state, reload, setData } = useApi(load);
  const opts = useApi(getCampaignOptions);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [written, setWritten] = useState<string | null>(null);
  const canWrite = session.can("agents.run") && canManage;

  const job = state.kind === "ready" ? state.data.job : "idle";
  const working = job === "scanning" || job === "previewing" || job === "importing";
  useEffect(() => {
    if (!working) return;
    const tm = window.setInterval(() => void getCampaign(id).then(setData).catch(() => undefined), 3000);
    return () => window.clearInterval(tm);
  }, [working, id, setData]);

  async function act(f: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await f();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const back = (
    <Link href="/leads/campaigns" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("lcBack")}
    </Link>
  );
  if (state.kind === "loading") return <>{back}<Skeleton className="h-96 w-full" /></>;
  if (state.kind === "error") return <>{back}<ErrorBox message={errorMessage(state)} onRetry={() => void reload()} /></>;
  const c: LeadCampaignDetail = state.data;
  const o = opts.state.kind === "ready" ? opts.state.data : null;
  const groups = c.goal === "partners" ? o?.partners ?? [] : o?.industries ?? [];
  const chosen = c.industries.length ? groups.filter((g) => c.industries.includes(g.key)) : groups;
  const run = (kind: "scan" | "preview" | "import") => void act(async () => setData(await runCampaign(c.id, kind)));
  const [code, ...rest] = (c.job_error ?? "").split(": ");
  const fresh = c.leads.filter((l) => ["new", "researching", "qualified", "contact_prepared"].includes(l.stage));
  const writable = fresh.filter((l) => l.email);
  const phones = fresh.filter((l) => l.phone);   // Phase 15.1: WhatsApp (landlines are skipped by the server)

  return (
    <>
      {back}
      <PageHeader
        title={<span className="flex flex-wrap items-center gap-2"><span dir="auto" data-testid="campaign-title">{c.name}</span>{!c.is_active && <Badge>{t("lcPaused")}</Badge>}</span>}
        subtitle={`${c.code} · ${t(`goal_${c.goal}`)} · ${lang === "ar" ? c.city_name_ar : c.city_name}`}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button disabled={busy || working} onClick={() => void act(async () => setData(await updateCampaign(c.id, { is_active: !c.is_active })))} data-testid="campaign-toggle">
                {c.is_active ? t("lcPause") : t("lcResume")}
              </Button>
              <Button className="text-danger" disabled={busy || working} onClick={() => setConfirm(true)} data-testid="campaign-delete">{t("lcDelete")}</Button>
            </div>
          )
        }
      />
      <div className="grid gap-6">
        <Card>
          <div className="grid gap-3">
            <p className="text-sm">{t(`goalhint_${c.goal}`)}</p>
            <p className="text-xs text-muted">
              {chosen.map((g) => nm(g, lang)).join("، ")} · {t("lcImported", { n: c.imported_count, total: c.total_limit })}
            </p>
            <p className="text-xs text-muted">{t("lcSteps")}</p>
            {canManage && (
              <div className="flex flex-wrap gap-2">
                <Button disabled={busy || working} onClick={() => run("scan")} data-testid="campaign-scan">{c.scan ? t("lcScanAgain") : t("lcScan")}</Button>
                <Button disabled={busy || working || !c.is_active} onClick={() => run("preview")} data-testid="campaign-preview">{t("lcPreview")}</Button>
                {c.preview && c.preview.places.length > 0 && (
                  <Button variant="primary" disabled={busy || working || !c.is_active} onClick={() => run("import")} data-testid="campaign-import">
                    {t("lcImport", { n: c.preview.places.length })}
                  </Button>
                )}
              </div>
            )}
            {working && (
              <p role="status" className="flex items-center gap-2 text-sm" data-testid="campaign-working">
                <span className="h-2 w-2 animate-pulse rounded-full bg-primary" />
                {t(`lcJob_${job}`)}
              </p>
            )}
            {c.job === "failed" && c.job_error && (
              <p role="alert" className="text-sm text-danger" data-testid="campaign-error">
                {t("lcFailed")} {td(`err_${code}`, rest.join(": ") || c.job_error)}
              </p>
            )}
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            {c.last_import && (
              <p className="text-sm font-semibold" data-testid="campaign-last-import">
                {t("lcLastImport", { n: c.last_import.added })}
                {c.last_import.analyzed > 0 && ` · ${t("lcAnalyzed", { n: c.last_import.analyzed })}`}
                {c.last_import_at && <span className="text-xs font-normal text-muted"> · <bdi>{formatDateTime(lang, c.last_import_at)}</bdi></span>}
              </p>
            )}
          </div>
        </Card>

        {c.scan && o && (
          <Card title={t("lcScanTitle", { n: c.scan.places })} id="scan-title">
            <div className="grid gap-4" data-testid="campaign-scan-result">
              <CountsTable rows={c.scan.industries} names={o.industries} testId="scan-industries" />
              <p className="label">{t("lcPartnersTitle")}</p>
              <CountsTable rows={c.scan.partners} names={o.partners} testId="scan-partners" />
              {c.scan.other_categories.length > 0 && (
                <p className="text-xs text-muted">
                  {t("lcOther")}: <bdi dir="ltr">{c.scan.other_categories.slice(0, 10).map((x) => `${x.category} (${x.count})`).join(", ")}</bdi>
                </p>
              )}
              <p className="text-xs text-muted">{t("lcSource", { name: "Overture Maps Foundation (CDLA Permissive 2.0)", release: c.scan.release })}</p>
            </div>
          </Card>
        )}

        {c.preview && (
          <Card title={t("lcPreviewTitle", { n: c.preview.places.length })} id="preview-title">
            <div className="grid gap-3" data-testid="campaign-preview-result">
              <p className="text-xs text-muted">
                {t("lcSkipped", { known: c.preview.skipped.known, dup: c.preview.skipped.duplicate, dnc: c.preview.skipped.do_not_contact })}
                <br />
                {t("lcLimits", { run: c.preview.limits.run, campaign: c.preview.limits.campaign_left, today: c.preview.limits.today_left })}
              </p>
              {c.preview.places.length === 0 ? (
                <p className="text-sm text-muted">{t("lcNothing")}</p>
              ) : (
                <ul className="divide-y divide-border text-sm" data-testid="preview-places">
                  {c.preview.places.map((p) => (
                    <li key={p.ref} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                      <span className="min-w-0">
                        <span className="font-semibold" dir="auto">{p.name}</span>
                        <span className="block text-xs text-muted" dir="auto">
                          {p.category} {p.address && <>· {p.address}</>}
                        </span>
                      </span>
                      <span className="flex flex-wrap items-center gap-2 text-xs">
                        {p.phone && <bdi dir="ltr">{p.phone}</bdi>}
                        {p.website ? <bdi dir="ltr" className="max-w-[16rem] truncate">{p.website}</bdi> : <Badge>{t("lcNoSite")}</Badge>}
                        <Badge tone={p.priority === "high" ? "primary" : "neutral"}>{p.score}</Badge>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>
        )}

        {c.leads.length > 0 && (
          <Card title={t("lcLeads", { n: c.imported_count })} id="leads-title">
            {canWrite && (writable.length > 0 || phones.length > 0) && (
              <div className="mb-3 grid gap-1 border-b border-border pb-3">
                <div className="flex flex-wrap gap-2">
                  {writable.length > 0 && (
                    <Button disabled={busy} data-testid="campaign-write"
                      onClick={() => void act(async () => {
                        const r = await writeMessages(writable.slice(0, 50).map((l) => l.id));
                        setWritten(t("lcWriteDone", { n: r.queued, skipped: r.skipped.length }));
                      })}>
                      {t("lcWriteFirst", { n: Math.min(writable.length, 50) })}
                    </Button>
                  )}
                  {phones.length > 0 && (
                    <Button disabled={busy} data-testid="campaign-write-wa"
                      onClick={() => void act(async () => {
                        const r = await writeMessages(phones.slice(0, 50).map((l) => l.id), "outreach", "whatsapp");
                        const landlines = r.skipped.filter((x) => x.reason === "not_mobile").length;
                        setWritten(t("lcWriteDoneWa", { n: r.queued, landlines, skipped: r.skipped.length - landlines }));
                      })}>
                      {t("lcWriteFirstWa", { n: Math.min(phones.length, 50) })}
                    </Button>
                  )}
                </div>
                <p className="text-xs text-muted">{t("lcWriteHint")} {phones.length > 0 && t("lcWriteHintWa")}</p>
                {written && <p className="text-sm font-semibold" role="status" data-testid="campaign-written">{written} <Link href="/messages" className="text-primary hover:underline">{t("navMessages")}</Link></p>}
              </div>
            )}
            <ul className="divide-y divide-border text-sm" data-testid="campaign-leads">
              {c.leads.map((l) => (
                <li key={l.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                  <Link href={`/leads/${l.id}`} className="font-semibold hover:text-primary hover:underline" dir="auto">{l.name}</Link>
                  <span className="flex items-center gap-2 text-xs text-muted">
                    {l.analyzed && <span>{t("lcWebsiteRead")}</span>}
                    {l.industry && <span>{l.industry}</span>}
                    <Badge tone={l.priority === "high" ? "primary" : "neutral"}>{l.score ?? "—"}</Badge>
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
      <ConfirmDialog
        open={confirm}
        title={t("lcDelete")}
        message={t("lcDeleteConfirm")}
        confirmLabel={t("lcDelete")}
        danger
        busy={busy}
        onConfirm={() => void act(async () => { await deleteCampaign(c.id); router.replace("/leads/campaigns"); })}
        onClose={() => setConfirm(false)}
      />
    </>
  );
}
