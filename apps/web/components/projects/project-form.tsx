"use client";

import { type FormEvent, useEffect, useId, useState } from "react";
import { cleanAmount } from "@/components/leads/lead-form";
import { Badge, Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  ApiError,
  createProject,
  CURRENCIES,
  type Currency,
  type Department,
  listClients,
  listDepartments,
  listUsers,
  PROJECT_PRIORITIES,
  PROJECT_STATUSES,
  PROJECT_TYPES,
  type ProjectDetail,
  type ProjectInput,
  type ProjectPriority,
  type ProjectStatus,
  type ProjectType,
  updateProject,
  type UserItem,
} from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

export const projectStatusTone = (s: ProjectStatus) =>
  (s === "completed" ? "accent" : s === "in_progress" ? "primary" : s === "review" || s === "on_hold" ? "warn" : s === "cancelled" ? "danger" : "neutral") as
    | "accent"
    | "primary"
    | "warn"
    | "danger"
    | "neutral";

export const priorityTone = (p: ProjectPriority) => (p === "urgent" ? "danger" : p === "high" ? "warn" : "neutral") as "danger" | "warn" | "neutral";

/** A date-only value (YYYY-MM-DD) with a red "Overdue" marker. */
export function DueDate({ iso, overdue }: { iso: string | null; overdue: boolean }) {
  const { t, lang } = usePrefs();
  if (!iso) return <span className="text-muted">—</span>;
  const text = new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { day: "numeric", month: "short", year: "numeric" }).format(new Date(`${iso}T12:00:00`));
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {overdue && <Badge tone="danger">{t("pjOverdue")}</Badge>}
      <bdi className={`tabular-nums ${overdue ? "text-danger" : ""}`}>{text}</bdi>
    </span>
  );
}

/** Thin bar + percent; "No milestones" when there is nothing to measure. */
export function ProgressBar({ value, testId }: { value: number | null; testId?: string }) {
  const { t, lang } = usePrefs();
  if (value === null) return <span className="text-xs text-muted">{t("pjNoProgress")}</span>;
  return (
    <span className="flex min-w-[7rem] items-center gap-2" data-testid={testId}>
      <span className="h-1.5 flex-1 bg-surface-2" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} aria-label={t("pjProgress")}>
        <span className={`block h-full ${value === 100 ? "bg-accent" : "bg-primary"}`} style={{ width: `${value}%` }} />
      </span>
      <span className="w-9 text-end text-xs tabular-nums">{new Intl.NumberFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB").format(value)}%</span>
    </span>
  );
}

/** Search clients on the server (works with any number of clients) or choose "internal project". */
export function ClientPicker({ value, onChange, invalid }: { value: { id: string; name: string } | null; onChange: (v: { id: string; name: string } | null) => void; invalid?: boolean }) {
  const { t } = usePrefs();
  const id = useId();
  const [open, setOpen] = useState(!value);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<{ id: string; name: string }[] | null>(null);

  useEffect(() => {
    if (!open) return;
    const h = setTimeout(() => {
      listClients({ q: q.trim(), limit: 8, sort: "name" })
        .then((p) => setResults(p.items.map((c) => ({ id: c.id, name: c.name }))))
        .catch(() => setResults([]));
    }, 250);
    return () => clearTimeout(h);
  }, [q, open]);

  if (!open)
    return (
      <div className={`flex items-center justify-between gap-2 border px-3 py-2 ${invalid ? "border-danger" : "border-border"}`} data-testid="client-picker">
        {value ? (
          <span className="font-semibold" dir="auto" data-testid="client-picker-value">
            {value.name}
          </span>
        ) : (
          <Badge>{t("pjClientNone")}</Badge>
        )}
        <Button onClick={() => setOpen(true)} data-testid="client-picker-change">
          {t("pjClientChange")}
        </Button>
      </div>
    );

  return (
    <div className={`border p-2 ${invalid ? "border-danger" : "border-border"}`} data-testid="client-picker">
      <input
        type="search"
        aria-label={t("pjClientSearch")}
        aria-controls={`${id}-list`}
        placeholder={t("pjClientSearch")}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        className={inputClass}
        data-testid="client-picker-search"
      />
      <ul id={`${id}-list`} className="mt-2 grid max-h-56 gap-1 overflow-auto" role="listbox" aria-label={t("pjClient")}>
        <li>
          <button
            type="button"
            role="option"
            aria-selected={value === null}
            onClick={() => {
              onChange(null);
              setOpen(false);
            }}
            className="w-full px-2 py-1.5 text-start text-sm text-muted hover:bg-surface-2"
            data-testid="client-picker-none"
          >
            {t("pjClientNone")}
          </button>
        </li>
        {results?.map((c) => (
          <li key={c.id}>
            <button
              type="button"
              role="option"
              aria-selected={value?.id === c.id}
              onClick={() => {
                onChange(c);
                setOpen(false);
              }}
              dir="auto"
              className="w-full px-2 py-1.5 text-start text-sm font-semibold hover:bg-surface-2"
              data-testid="client-picker-option"
            >
              {c.name}
            </button>
          </li>
        ))}
        {results?.length === 0 && <li className="px-2 py-1.5 text-sm text-muted">{t("pjClientNoMatch")}</li>}
      </ul>
    </div>
  );
}

/** Create (no `initial`) or edit a project. Milestones are managed on the project page; on create, starting ones can be listed. */
export function ProjectForm({
  initial,
  presetClient,
  onSaved,
  onCancel,
}: {
  initial?: ProjectDetail;
  presetClient?: { id: string; name: string };
  onSaved: (p: ProjectDetail) => void;
  onCancel: () => void;
}) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [form, setForm] = useState({
    name: initial?.name ?? "",
    type: (initial?.type ?? "website") as ProjectType,
    status: (initial?.status ?? "planning") as ProjectStatus,
    priority: (initial?.priority ?? "normal") as ProjectPriority,
    start_date: initial?.start_date ?? "",
    due_date: initial?.due_date ?? "",
    budget: (initial?.budget ?? "").replace(/\.00$/, ""),
    currency: (initial?.currency ?? "EGP") as Currency,
    manager_user_id: initial?.manager?.id ?? "",
    department_key: initial?.department?.key ?? "",
    description: initial?.description ?? "",
    milestones: "",
  });
  const [client, setClient] = useState<{ id: string; name: string } | null>(initial ? initial.client : presetClient ?? null);
  const [users, setUsers] = useState<UserItem[] | null>(null);
  const [departments, setDepartments] = useState<Department[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);

  useEffect(() => {
    listUsers().then(setUsers).catch(() => setUsers([]));
    listDepartments().then(setDepartments).catch(() => setDepartments([]));
  }, []);

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setError(null);
  };
  const invalid = (...f: string[]) => (error?.field && f.includes(error.field) ? " !border-danger" : "");
  const datesOk = !form.start_date || !form.due_date || form.due_date >= form.start_date;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: ProjectInput = {
      name: form.name.trim(),
      client_id: client?.id ?? null,
      type: form.type,
      status: form.status,
      priority: form.priority,
      start_date: form.start_date || null,
      due_date: form.due_date || null,
      budget: form.budget.replace(/\.$/, "") || null,
      currency: form.currency,
      manager_user_id: form.manager_user_id || null,
      department_key: form.department_key || null,
      description: form.description.trim() || null,
    };
    if (!initial) body.milestones = form.milestones.split("\n").map((s) => s.trim()).filter(Boolean);
    try {
      onSaved(initial ? await updateProject(initial.id, body) : await createProject(body));
    } catch (err) {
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

  const managers = (users ?? []).filter((u) => u.is_active || u.id === initial?.manager?.id);
  const depts = (departments ?? []).filter((d) => d.is_active || d.key === initial?.department?.key);

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="project-form" noValidate>
      <Field label={t("pjName")}>
        <input name="name" dir="auto" required maxLength={200} value={form.name} onChange={set("name")} className={inputClass + invalid("name")} />
      </Field>
      <div className="grid gap-1.5">
        <span className="text-sm font-semibold">{t("pjClient")}</span>
        <ClientPicker
          value={client}
          invalid={error?.field === "client_id"}
          onChange={(c) => {
            setClient(c);
            setError(null);
          }}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label={t("pjType")}>
          <select name="type" value={form.type} onChange={set("type")} className={inputClass}>
            {PROJECT_TYPES.map((x) => (
              <option key={x} value={x}>
                {td(`ptype_${x}`, x)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("pjStatus")}>
          <select name="status" value={form.status} onChange={set("status")} className={inputClass}>
            {PROJECT_STATUSES.map((x) => (
              <option key={x} value={x}>
                {td(`pstatus_${x}`, x)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("pjPriority")}>
          <select name="priority" value={form.priority} onChange={set("priority")} className={inputClass}>
            {PROJECT_PRIORITIES.map((x) => (
              <option key={x} value={x}>
                {td(`ppriority_${x}`, x)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("pjStart")}>
          <input name="start_date" type="date" dir="ltr" value={form.start_date} onChange={set("start_date")} className={inputClass + invalid("start_date")} />
        </Field>
        <Field label={t("pjDue")} hint={!datesOk ? t("err_due_before_start") : undefined}>
          <input name="due_date" type="date" dir="ltr" min={form.start_date || undefined} value={form.due_date} onChange={set("due_date")} className={inputClass + (!datesOk ? " !border-danger" : "") + invalid("due_date")} />
        </Field>
        <Field label={t("pjBudget")}>
          <div className="flex" dir="ltr">
            <input
              name="budget"
              inputMode="decimal"
              dir="ltr"
              autoComplete="off"
              placeholder="0"
              value={form.budget}
              onChange={(e) => {
                setForm((f) => ({ ...f, budget: cleanAmount(e.target.value) }));
                setError(null);
              }}
              className={`${inputClass} min-w-0 flex-1 tabular-nums${invalid("budget")}`}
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
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("pjManager")}>
          <select name="manager_user_id" value={form.manager_user_id} onChange={set("manager_user_id")} className={inputClass + invalid("manager_user_id")} disabled={users === null}>
            <option value="">—</option>
            {managers.map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("pjDepartment")}>
          <select name="department_key" value={form.department_key} onChange={set("department_key")} className={inputClass + invalid("department_key")} disabled={departments === null}>
            <option value="">—</option>
            {depts.map((d) => (
              <option key={d.key} value={d.key}>
                {lang === "ar" ? d.name_ar : d.name_en}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field label={t("pjDescription")}>
        <textarea name="description" dir="auto" rows={3} maxLength={5000} value={form.description} onChange={set("description")} className={`${inputClass} h-auto py-2`} />
      </Field>
      {!initial && (
        <Field label={t("pjMilestonesStart")} hint={t("pjMilestonesStartHint")}>
          <textarea name="milestones" dir="auto" rows={4} value={form.milestones} onChange={set("milestones")} className={`${inputClass} h-auto py-2${invalid("milestones")}`} />
        </Field>
      )}
      {error && (
        <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
          {error.text}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !form.name.trim() || !datesOk} data-testid="project-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
