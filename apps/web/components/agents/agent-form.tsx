"use client";

import { type FormEvent, useEffect, useState } from "react";
import { Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import { type AgentDetail, type AgentInput, ApiError, createAgent, type Department, listDepartments, updateAgent } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

export const statusTone = (s: string) => (s === "active" ? "accent" : s === "paused" ? "warn" : s === "disabled" ? "danger" : "neutral") as "accent" | "warn" | "danger" | "neutral";

function useFormError() {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);
  const fail = (err: unknown) => {
    const field = err instanceof ApiError && typeof err.detail?.field === "string" ? err.detail.field : undefined;
    setError({ text: err instanceof ApiError && err.status === 422 && !err.code ? t("err_validation") : errorText(err), field });
  };
  return { error, setError, fail };
}

function FormError({ text }: { text: string }) {
  return (
    <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
      {text}
    </p>
  );
}

/** Create (no `initial`) or edit (with `initial`) an AI employee's profile, department and responsibilities. */
export function AgentForm({
  initial,
  defaultDepartment,
  onSaved,
  onCancel,
}: {
  initial?: AgentDetail;
  defaultDepartment?: string;
  onSaved: (a: AgentDetail) => void;
  onCancel: () => void;
}) {
  const { t, lang } = usePrefs();
  const { error, setError, fail } = useFormError();
  const [form, setForm] = useState({
    key: "",
    name: initial?.name ?? "",
    name_ar: initial?.name_ar ?? "",
    job_title: initial?.job_title ?? "",
    job_title_ar: initial?.job_title_ar ?? "",
    department_key: initial?.department.key ?? defaultDepartment ?? "",
    avatar_initials: initial?.avatar_initials ?? "",
    description: initial?.description ?? "",
    responsibilities: (initial?.responsibilities ?? []).join("\n"),
    role_instructions: "",
  });
  const [departments, setDepartments] = useState<Department[] | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listDepartments()
      .then(setDepartments)
      .catch(() => setDepartments([]));
  }, []);

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setError(null);
  };
  const invalid = (...fields: string[]) => (error?.field && fields.includes(error.field) ? " !border-danger" : "");
  const moving = initial && form.department_key !== initial.department.key;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: AgentInput = {
      name: form.name.trim(),
      name_ar: form.name_ar.trim() || null,
      job_title: form.job_title.trim(),
      job_title_ar: form.job_title_ar.trim() || null,
      department_key: form.department_key,
      avatar_initials: form.avatar_initials.trim() || null,
      description: form.description.trim() || null,
      responsibilities: form.responsibilities.split("\n").map((s) => s.trim()).filter(Boolean),
    };
    try {
      let saved: AgentDetail;
      if (initial) {
        saved = await updateAgent(initial.key, body);
      } else {
        if (form.key.trim()) body.key = form.key.trim();
        if (form.role_instructions.trim()) body.role_instructions = form.role_instructions;
        saved = await createAgent(body);
      }
      onSaved(saved);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  const deptOptions = (departments ?? []).filter((d) => d.is_active || d.key === initial?.department.key);

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="agent-form" noValidate>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("agNameAr")}>
          <input name="name_ar" dir="rtl" lang="ar" maxLength={100} value={form.name_ar} onChange={set("name_ar")} className={inputClass + invalid("name_ar")} />
        </Field>
        <Field label={t("agName")}>
          <input name="name" dir="ltr" lang="en" required maxLength={100} value={form.name} onChange={set("name")} className={inputClass + invalid("name")} />
        </Field>
        <Field label={t("agJobTitleAr")}>
          <input name="job_title_ar" dir="rtl" lang="ar" maxLength={120} value={form.job_title_ar} onChange={set("job_title_ar")} className={inputClass + invalid("job_title_ar")} />
        </Field>
        <Field label={t("agJobTitle")}>
          <input name="job_title" dir="ltr" lang="en" required maxLength={120} value={form.job_title} onChange={set("job_title")} className={inputClass + invalid("job_title")} />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-[1fr_160px]">
        <Field label={t("agDepartment")} hint={moving && initial?.is_department_head ? t("agMoveHint") : undefined}>
          <select name="department_key" required value={form.department_key} onChange={set("department_key")} className={inputClass + invalid("department_key")} disabled={departments === null}>
            <option value="" disabled>
              —
            </option>
            {deptOptions.map((d) => (
              <option key={d.key} value={d.key}>
                {lang === "ar" ? d.name_ar : d.name_en}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("agInitials")}>
          <input name="avatar_initials" dir="ltr" maxLength={3} value={form.avatar_initials} onChange={set("avatar_initials")} className={`${inputClass} uppercase${invalid("avatar_initials")}`} />
        </Field>
      </div>
      {!initial && (
        <Field label={t("deptKey")} hint={t("agKeyHint")}>
          <input name="key" dir="ltr" maxLength={50} placeholder="e.g. seo-specialist" value={form.key} onChange={set("key")} className={inputClass + invalid("key")} />
        </Field>
      )}
      <Field label={t("deptDescription")}>
        <textarea name="description" dir="auto" maxLength={2000} rows={2} value={form.description} onChange={set("description")} className={`${inputClass} h-auto py-2`} />
      </Field>
      <Field label={t("agResponsibilities")} hint={t("agResponsibilitiesHint")}>
        <textarea name="responsibilities" dir="auto" rows={5} value={form.responsibilities} onChange={set("responsibilities")} className={`${inputClass} h-auto py-2${invalid("responsibilities")}`} />
      </Field>
      {!initial && (
        <Field label={t("agRoleInstructions")} hint={t("agRoleInstructionsHint")}>
          <textarea name="role_instructions" dir="auto" rows={5} maxLength={20000} value={form.role_instructions} onChange={set("role_instructions")} className={`${inputClass} h-auto py-2 font-mono text-xs`} placeholder="# Role: …" />
        </Field>
      )}
      {!initial && <p className="text-xs text-muted">{t("agCreatedHint")}</p>}
      {error && <FormError text={error.text} />}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !form.name.trim() || !form.job_title.trim() || !form.department_key} data-testid="agent-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}

/** Edit the role part of the instructions. The shared rules are shown, never edited. */
export function InstructionsForm({ agent, onSaved, onCancel }: { agent: AgentDetail; onSaved: (a: AgentDetail) => void; onCancel: () => void }) {
  const { t } = usePrefs();
  const { error, setError, fail } = useFormError();
  const [text, setText] = useState(agent.role_instructions);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateAgent(agent.key, { role_instructions: text }));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="instructions-form" noValidate>
      <Field label={t("agRoleInstructions")} hint={t("agRoleInstructionsHint")}>
        <textarea
          name="role_instructions"
          dir="auto"
          rows={14}
          maxLength={20000}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setError(null);
          }}
          className={`${inputClass} h-auto py-2 font-mono text-xs leading-relaxed`}
        />
      </Field>
      <p className="border-s-2 border-mint bg-surface-2 p-3 text-xs text-muted">{t("agSharedRulesHint")}</p>
      {error && <FormError text={error.text} />}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy} data-testid="instructions-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
