"use client";

import { type FormEvent, useEffect, useState } from "react";
import { Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import { ApiError, createDepartment, type DepartmentDetail, type DepartmentInput, listUsers, updateDepartment, type UserItem } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

/** Create (no `initial`) or edit (with `initial`) a department. Calls onSaved with the saved department. */
export function DepartmentForm({ initial, onSaved, onCancel }: { initial?: DepartmentDetail; onSaved: (d: DepartmentDetail) => void; onCancel: () => void }) {
  const { t, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [form, setForm] = useState({
    key: "",
    name_en: initial?.name_en ?? "",
    name_ar: initial?.name_ar ?? "",
    description: initial?.description ?? "",
    sort_order: initial ? String(initial.sort_order) : "",
    manager_user_id: initial?.manager?.id ?? "",
    head_agent_id: initial?.head_agent?.id ?? "",
  });
  const [users, setUsers] = useState<UserItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);

  useEffect(() => {
    listUsers().then(setUsers).catch(() => setUsers([]));
  }, []);

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setError(null); // the message refers to the old value
  };
  const invalid = (field: string) => (error?.field === field ? " !border-danger" : "");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: DepartmentInput = {
      name_en: form.name_en.trim(),
      name_ar: form.name_ar.trim(),
      description: form.description.trim() || null,
      manager_user_id: form.manager_user_id || null,
    };
    if (form.sort_order.trim()) body.sort_order = Number(form.sort_order);
    try {
      let saved: DepartmentDetail;
      if (initial) {
        body.head_agent_id = form.head_agent_id || null;
        saved = await updateDepartment(initial.key, body);
      } else {
        if (form.key.trim()) body.key = form.key.trim();
        saved = await createDepartment(body);
      }
      onSaved(saved);
    } catch (err) {
      const field = err instanceof ApiError && typeof err.detail?.field === "string" ? err.detail.field : undefined;
      setError({ text: err instanceof ApiError && err.status === 422 && !err.code ? t("err_validation") : errorText(err), field });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="department-form" noValidate>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("deptNameAr")}>
          <input name="name_ar" dir="rtl" lang="ar" required maxLength={100} value={form.name_ar} onChange={set("name_ar")} className={inputClass + invalid("name_ar")} />
        </Field>
        <Field label={t("deptNameEn")}>
          <input name="name_en" dir="ltr" lang="en" required maxLength={100} value={form.name_en} onChange={set("name_en")} className={inputClass + invalid("name_en")} />
        </Field>
      </div>
      {!initial && (
        <Field label={t("deptKey")} hint={t("deptKeyHint")}>
          <input name="key" dir="ltr" maxLength={50} placeholder="e.g. quality-assurance" value={form.key} onChange={set("key")} className={inputClass + invalid("key")} />
        </Field>
      )}
      <Field label={t("deptDescription")}>
        <textarea name="description" dir="auto" maxLength={2000} rows={3} value={form.description} onChange={set("description")} className={`${inputClass} h-auto py-2`} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-[1fr_120px]">
        <Field label={t("deptManager")}>
          <select name="manager_user_id" value={form.manager_user_id} onChange={set("manager_user_id")} className={inputClass + invalid("manager_user_id")} disabled={users === null}>
            <option value="">{t("deptNone")}</option>
            {(users ?? []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name} ({u.email})
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("deptSortOrder")}>
          <input name="sort_order" type="number" min={0} max={10000} value={form.sort_order} onChange={set("sort_order")} className={inputClass} dir="ltr" />
        </Field>
      </div>
      {initial && (
        <Field label={t("deptHeadAgent")} hint={t("deptHeadAgentHint")}>
          <select name="head_agent_id" value={form.head_agent_id} onChange={set("head_agent_id")} className={inputClass + invalid("head_agent_id")}>
            <option value="">{t("deptNone")}</option>
            {initial.agents.map((a) => (
              <option key={a.id} value={a.id}>
                {lang === "ar" ? a.name_ar ?? a.name : a.name} — {lang === "ar" ? a.job_title_ar ?? a.job_title : a.job_title}
              </option>
            ))}
          </select>
        </Field>
      )}
      {error && (
        <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
          {error.text}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !form.name_en.trim() || !form.name_ar.trim()} data-testid="department-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
