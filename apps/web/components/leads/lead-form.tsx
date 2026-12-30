"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { PhoneInput, type PhoneValue } from "@/components/phone-input";
import { Badge, Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  ApiError,
  CLIENT_SOURCES,
  type ClientSource,
  createLead,
  CURRENCIES,
  type Currency,
  type DuplicateLead,
  LEAD_PRIORITIES,
  type LeadDetail,
  type LeadPriority,
  type LeadInput,
  type LeadStage,
  listUsers,
  updateLead,
  type UserItem,
} from "@/lib/api";
import { formatShortDateTime } from "@/lib/i18n";
import { checkPhone, splitPhone } from "@/lib/phone";
import { usePrefs } from "@/lib/prefs";

export const stageTone = (s: LeadStage) =>
  (s === "won"
    ? "accent"
    : s === "lost"
      ? "danger"
      : s === "proposal" || s === "negotiation"
        ? "primary"
        : s === "qualified" || s === "contact_prepared" || s === "responded"
          ? "warn"
          : "neutral") as
    | "accent"
    | "danger"
    | "primary"
    | "warn"
    | "neutral";

/** "2026-12-26T10:00" for <input type="datetime-local">, in the browser's time zone. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Local "2026-12-26T10:00" → ISO with time zone, or null. */
export const fromLocalInput = (v: string) => (v ? new Date(v).toISOString() : null);

export function followUpState(iso: string | null, now = Date.now()): "overdue" | "today" | "later" | null {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  if (t < now) return "overdue";
  const end = new Date(now);
  end.setHours(24, 0, 0, 0);
  return t < end.getTime() ? "today" : "later";
}

/** Follow-up date with a red "Overdue" / amber "Today" marker. */
export function FollowUpChip({ iso, testId }: { iso: string | null; testId?: string }) {
  const { t, lang } = usePrefs();
  const state = followUpState(iso);
  if (!iso || !state) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5 text-xs" data-testid={testId}>
      {state === "overdue" && <Badge tone="danger">{t("ldOverdue")}</Badge>}
      {state === "today" && <Badge tone="warn">{t("ldToday")}</Badge>}
      <bdi className={`tabular-nums ${state === "overdue" ? "text-danger" : "text-muted"}`}>{formatShortDateTime(lang, iso)}</bdi>
    </span>
  );
}

/**
 * Keep only a money amount while typing: digits and one decimal point, at most 2 decimals and
 * 10 whole digits. Arabic-Indic digits (٠١٢…) become 0-9; commas, letters and spaces are dropped.
 */
export function cleanAmount(text: string): string {
  const latin = text
    .replace(/[\u0660-\u0669]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[\u06F0-\u06F9]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/\u066B/g, ".");
  const kept = latin.replace(/[^\d.]/g, "");
  const [whole, ...rest] = kept.split(".");
  const intPart = whole.replace(/^0+(?=\d)/, "").slice(0, 10);
  return rest.length ? `${intPart || "0"}.${rest.join("").slice(0, 2)}` : intPart;
}

const TEXT_FIELDS = ["name", "contact_name", "email", "website", "country", "city", "service", "notes", "industry", "next_action", "found_url"] as const;

/** Priority badge (only "high" and "low" stand out). */
export function PriorityBadge({ priority }: { priority: LeadPriority }) {
  const { td } = usePrefs();
  if (priority === "normal") return null;
  return <Badge tone={priority === "high" ? "danger" : "neutral"}>{td(`lprio_${priority}`, priority)}</Badge>;
}

/** The "this company is already here" answer: links to the existing lead(s). */
export function DuplicateNotice({ leads }: { leads: DuplicateLead[] }) {
  const { t, td } = usePrefs();
  return (
    <div role="alert" className="bg-warn-soft p-3 text-sm" data-testid="duplicate-notice">
      <p className="font-semibold">{t("ldDuplicateTitle")}</p>
      <ul className="mt-1 grid gap-1">
        {leads.map((d) => (
          <li key={d.id} className="flex flex-wrap items-center gap-2">
            <Link href={`/leads/${d.id}`} className="font-semibold text-primary hover:underline" dir="auto">{d.name}</Link>
            <span className="text-xs text-muted">{d.matched.map((m) => td(`ldMatched_${m}`, m)).join("، ")}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Create (no `initial`) or edit a lead's details. Stage, follow-up and conversion are changed on the lead page. */
export function LeadForm({ initial, onSaved, onCancel }: { initial?: LeadDetail; onSaved: (l: LeadDetail) => void; onCancel: () => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [form, setForm] = useState({
    name: initial?.name ?? "",
    contact_name: initial?.contact_name ?? "",
    email: initial?.email ?? "",
    website: initial?.website ?? "",
    country: initial?.country ?? "",
    city: initial?.city ?? "",
    service: initial?.service ?? "",
    notes: initial?.notes ?? "",
    source: (initial?.source ?? "other") as ClientSource,
    estimated_value: (initial?.estimated_value ?? "").replace(/\.00$/, ""),
    currency: (initial?.currency ?? "EGP") as Currency,
    owner_user_id: initial?.owner?.id ?? "",
    next_follow_up_at: "",
    next_follow_up_note: "",
    industry: initial?.industry ?? "",
    next_action: initial?.next_action ?? "",
    found_url: initial?.found_url ?? "",
    priority: (initial?.priority ?? "normal") as LeadPriority,
  });
  const [dups, setDups] = useState<DuplicateLead[] | null>(null);
  const [phone, setPhone] = useState<PhoneValue>(() => splitPhone(initial?.phone));
  const phoneOk = checkPhone(phone.national, phone.country).valid;
  const [users, setUsers] = useState<UserItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);

  useEffect(() => {
    listUsers()
      .then(setUsers)
      .catch(() => setUsers([]));
  }, []);

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setError(null);
    setDups(null);
  };
  const invalid = (f: string) => (error?.field === f ? " !border-danger" : "");
  const valueOk = form.estimated_value === "" || /^\d{1,10}(\.\d{1,2})?$/.test(form.estimated_value.trim());

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setDups(null);
    const body: LeadInput = {
      priority: form.priority,
      source: form.source,
      currency: form.currency,
      owner_user_id: form.owner_user_id || null,
      estimated_value: form.estimated_value.trim() || null,
    };
    const fields = body as Record<string, string | null>;
    for (const f of TEXT_FIELDS) fields[f] = f === "name" ? form.name.trim() : form[f].trim() || null;
    body.phone = phone.national.trim() || null;
    if (body.phone) body.phone_country = phone.country;
    if (!initial && form.next_follow_up_at) {
      body.next_follow_up_at = fromLocalInput(form.next_follow_up_at);
      body.next_follow_up_note = form.next_follow_up_note.trim() || null;
    }
    try {
      onSaved(initial ? await updateLead(initial.id, body) : await createLead(body));
    } catch (err) {
      if (err instanceof ApiError && err.code === "duplicate_lead" && Array.isArray(err.detail?.leads)) {
        setDups(err.detail.leads as DuplicateLead[]);
        return;
      }
      let field: string | undefined;
      if (err instanceof ApiError) {
        const raw = err.detail as unknown;
        if (typeof err.detail?.field === "string") field = err.detail.field;
        else if (Array.isArray(raw)) field = String((raw as { loc?: unknown[] }[])[0]?.loc?.at(-1) ?? "");
      }
      setError({ text: err instanceof ApiError && err.status === 422 && !err.code ? t("err_validation") : errorText(err), field });
    } finally {
      setBusy(false);
    }
  }

  const owners = (users ?? []).filter((u) => u.is_active || u.id === initial?.owner?.id);

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="lead-form" noValidate>
      <Field label={t("ldName")}>
        <input name="name" dir="auto" required maxLength={200} value={form.name} onChange={set("name")} className={inputClass + invalid("name")} />
      </Field>
      <Field label={t("ldService")}>
        <input name="service" dir="auto" maxLength={200} placeholder={t("ldServicePlaceholder")} value={form.service} onChange={set("service")} className={inputClass + invalid("service")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("clContact")}>
          <input name="contact_name" dir="auto" maxLength={120} value={form.contact_name} onChange={set("contact_name")} className={inputClass + invalid("contact_name")} />
        </Field>
        <Field label={t("clEmail")}>
          <input name="email" type="email" dir="ltr" maxLength={254} value={form.email} onChange={set("email")} className={inputClass + invalid("email")} />
        </Field>
      </div>
      <PhoneInput
        label={t("clPhone")}
        value={phone}
        serverError={error?.field === "phone"}
        onChange={(v) => {
          setPhone(v);
          setError(null);
        }}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("ldValue")}>
          <div className="flex" dir="ltr">
            <input
              name="estimated_value"
              inputMode="decimal"
              dir="ltr"
              placeholder="0"
              value={form.estimated_value}
              onChange={(e) => {
                setForm((f) => ({ ...f, estimated_value: cleanAmount(e.target.value) }));
                setError(null);
              }}
              onBlur={() => setForm((f) => ({ ...f, estimated_value: f.estimated_value.replace(/\.$/, "") }))}
              autoComplete="off"
              className={`${inputClass} min-w-0 flex-1 tabular-nums${!valueOk ? " !border-danger" : ""}${invalid("estimated_value")}`}
            />
            <select name="currency" aria-label={t("ldCurrency")} value={form.currency} onChange={set("currency")} className={`${inputClass} !w-[5.5rem] shrink-0 border-s-0 px-2`}>
              {CURRENCIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </Field>
        <Field label={t("clSource")}>
          <select name="source" value={form.source} onChange={set("source")} className={inputClass}>
            {CLIENT_SOURCES.map((s) => (
              <option key={s} value={s}>
                {td(`csource_${s}`, s)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("clCountry")}>
          <input name="country" dir="auto" maxLength={80} value={form.country} onChange={set("country")} className={inputClass} />
        </Field>
        <Field label={t("clCity")}>
          <input name="city" dir="auto" maxLength={80} value={form.city} onChange={set("city")} className={inputClass} />
        </Field>
        <Field label={t("clWebsite")}>
          <input name="website" dir="ltr" maxLength={255} placeholder="example.com" value={form.website} onChange={set("website")} className={inputClass + invalid("website")} />
        </Field>
        <Field label={t("ldIndustry")}>
          <input name="industry" dir="auto" maxLength={120} value={form.industry} onChange={set("industry")} className={inputClass + invalid("industry")} />
        </Field>
        <Field label={t("ldPriority")}>
          <select name="priority" value={form.priority} onChange={set("priority")} className={inputClass}>
            {LEAD_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {td(`lprio_${p}`, p)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("ldFoundUrl")}>
          <input name="found_url" dir="ltr" maxLength={500} placeholder="https://" value={form.found_url} onChange={set("found_url")} className={inputClass + invalid("found_url")} />
        </Field>
        <Field label={t("clOwner")}>
          <select name="owner_user_id" value={form.owner_user_id} onChange={set("owner_user_id")} className={inputClass + invalid("owner_user_id")} disabled={users === null}>
            <option value="">—</option>
            {owners.map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
              </option>
            ))}
          </select>
        </Field>
      </div>
      {!initial && (
        <div className="grid gap-4 border-s-2 border-mint bg-surface-2 p-3 sm:grid-cols-2">
          <Field label={`${t("ldFollowUp")} — ${t("ldFollowUpWhen")}`}>
            <input name="next_follow_up_at" type="datetime-local" dir="ltr" value={form.next_follow_up_at} onChange={set("next_follow_up_at")} className={inputClass} />
          </Field>
          <Field label={t("ldFollowUpNote")}>
            <input name="next_follow_up_note" dir="auto" maxLength={300} placeholder={t("ldFollowUpNotePlaceholder")} value={form.next_follow_up_note} onChange={set("next_follow_up_note")} className={inputClass} />
          </Field>
        </div>
      )}
      <Field label={t("ldNextAction")}>
        <input name="next_action" dir="auto" maxLength={300} placeholder={t("ldNextActionPlaceholder")} value={form.next_action} onChange={set("next_action")} className={inputClass + invalid("next_action")} />
      </Field>
      <Field label={t("clNotes")}>
        <textarea name="notes" dir="auto" rows={3} maxLength={5000} value={form.notes} onChange={set("notes")} className={`${inputClass} h-auto py-2`} />
      </Field>
      {dups && <DuplicateNotice leads={dups} />}
      {error && (
        <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
          {error.text}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !form.name.trim() || !phoneOk || !valueOk} data-testid="lead-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
