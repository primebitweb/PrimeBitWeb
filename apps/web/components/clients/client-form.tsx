"use client";

import { type FormEvent, useEffect, useState } from "react";
import { PhoneInput, type PhoneValue } from "@/components/phone-input";
import { Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  ApiError,
  CLIENT_SOURCES,
  CLIENT_STATUSES,
  type ClientDetail,
  type ClientInput,
  type ClientSource,
  type ClientStatus,
  createClient,
  listUsers,
  updateClient,
  type UserItem,
} from "@/lib/api";
import { checkPhone, splitPhone } from "@/lib/phone";
import { usePrefs } from "@/lib/prefs";

export const clientStatusTone = (s: string) => (s === "active" ? "accent" : s === "on_hold" ? "warn" : "neutral") as "accent" | "warn" | "neutral";

const FIELDS = ["name", "contact_name", "email", "website", "country", "city", "industry", "notes"] as const;

/** Create (no `initial`) or edit a client. */
export function ClientForm({ initial, onSaved, onCancel }: { initial?: ClientDetail; onSaved: (c: ClientDetail) => void; onCancel: () => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [form, setForm] = useState({
    name: initial?.name ?? "",
    contact_name: initial?.contact_name ?? "",
    email: initial?.email ?? "",
    website: initial?.website ?? "",
    country: initial?.country ?? "",
    city: initial?.city ?? "",
    industry: initial?.industry ?? "",
    notes: initial?.notes ?? "",
    source: (initial?.source ?? "other") as ClientSource,
    status: (initial?.status ?? "active") as ClientStatus,
    preferred_language: initial?.preferred_language ?? "ar",
    owner_user_id: initial?.owner?.id ?? "",
  });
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
  };
  const invalid = (f: string) => (error?.field === f ? " !border-danger" : "");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: ClientInput = { source: form.source, status: form.status, preferred_language: form.preferred_language as "ar" | "en", owner_user_id: form.owner_user_id || null };
    const fields = body as Record<string, string | null>;
    for (const f of FIELDS) fields[f] = f === "name" ? form.name.trim() : form[f].trim() || null;
    // The server checks the number again with the same rules and stores it as +201001234567.
    body.phone = phone.national.trim() || null;
    if (body.phone) body.phone_country = phone.country;
    try {
      onSaved(initial ? await updateClient(initial.id, body) : await createClient(body));
    } catch (err) {
      let field: string | undefined;
      if (err instanceof ApiError) {
        const raw = err.detail as unknown;
        if (typeof err.detail?.field === "string") field = err.detail.field;
        else if (Array.isArray(raw)) field = String((raw as { loc?: unknown[] }[])[0]?.loc?.at(-1) ?? "");
      }
      const text = err instanceof ApiError && err.status === 422 && !err.code ? (field === "email" ? `${t("clEmail")}: ${t("err_validation")}` : t("err_validation")) : errorText(err);
      setError({ text, field });
    } finally {
      setBusy(false);
    }
  }

  // An inactive user who is already the account manager stays selectable.
  const owners = (users ?? []).filter((u) => u.is_active || u.id === initial?.owner?.id);
  if (initial?.owner && users && !owners.some((u) => u.id === initial.owner!.id)) owners.push({ ...initial.owner, is_active: false, roles: [] });

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="client-form" noValidate>
      <Field label={t("clName")}>
        <input name="name" dir="auto" required maxLength={200} value={form.name} onChange={set("name")} className={inputClass + invalid("name")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("clContact")}>
          <input name="contact_name" dir="auto" maxLength={120} value={form.contact_name} onChange={set("contact_name")} className={inputClass + invalid("contact_name")} />
        </Field>
        <Field label={t("clEmail")}>
          <input name="email" type="email" dir="ltr" maxLength={254} value={form.email} onChange={set("email")} className={inputClass + invalid("email")} />
        </Field>
        <Field label={t("clWebsite")}>
          <input name="website" dir="ltr" maxLength={255} placeholder="example.com" value={form.website} onChange={set("website")} className={inputClass + invalid("website")} />
        </Field>
        <Field label={t("clCountry")}>
          <input name="country" dir="auto" maxLength={80} value={form.country} onChange={set("country")} className={inputClass + invalid("country")} />
        </Field>
        <Field label={t("clCity")}>
          <input name="city" dir="auto" maxLength={80} value={form.city} onChange={set("city")} className={inputClass + invalid("city")} />
        </Field>
        <Field label={t("clIndustry")}>
          <input name="industry" dir="auto" maxLength={100} value={form.industry} onChange={set("industry")} className={inputClass + invalid("industry")} />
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
        <Field label={t("clStatus")}>
          <select name="status" value={form.status} onChange={set("status")} className={inputClass}>
            {CLIENT_STATUSES.map((s) => (
              <option key={s} value={s}>
                {td(`cstatus_${s}`, s)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("clLanguage")}>
          <select name="preferred_language" value={form.preferred_language} onChange={set("preferred_language")} className={inputClass}>
            <option value="ar">العربية</option>
            <option value="en">English</option>
          </select>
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
      <Field label={t("clOwner")}>
        <select name="owner_user_id" value={form.owner_user_id} onChange={set("owner_user_id")} className={inputClass + invalid("owner_user_id")} disabled={users === null}>
          <option value="">—</option>
          {owners.map((u) => (
            <option key={u.id} value={u.id}>
              {u.full_name} ({u.email})
            </option>
          ))}
        </select>
      </Field>
      <Field label={t("clNotes")} hint={t("clNotesHint")}>
        <textarea name="notes" dir="auto" rows={4} maxLength={5000} value={form.notes} onChange={set("notes")} className={`${inputClass} h-auto py-2${invalid("notes")}`} />
      </Field>
      {error && (
        <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
          {error.text}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !form.name.trim() || !phoneOk} data-testid="client-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
