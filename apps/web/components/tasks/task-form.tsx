"use client";

import { type FormEvent, useEffect, useId, useState } from "react";
import { DueDate, priorityTone } from "@/components/projects/project-form";
import { Badge, Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  getProject,
  ApiError,
  createTask,
  listProjects,
  listUsers,
  PROJECT_PRIORITIES,
  type ProjectPriority,
  TASK_STATUSES,
  type TaskDetail,
  type TaskInput,
  type TaskItem,
  type TaskStatus,
  updateTask,
  type UserItem,
} from "@/lib/api";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

export const taskStatusTone = (s: TaskStatus) => (s === "done" ? "accent" : s === "in_progress" ? "primary" : s === "review" ? "warn" : "neutral") as "accent" | "primary" | "warn" | "neutral";

/** Change a task's status right from a list or board (no drag and drop needed; works with a keyboard and on phones). */
export function TaskStatusSelect({ task, onSaved, disabled }: { task: TaskItem; onSaved: (t: TaskDetail) => void; disabled?: boolean }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <span className="inline-grid gap-1">
      <select
        aria-label={`${t("tkStatus")}: ${task.title}`}
        value={task.status}
        disabled={disabled || busy}
        onChange={async (e) => {
          setBusy(true);
          setError(null);
          try {
            onSaved(await updateTask(task.id, { status: e.target.value as TaskStatus }));
          } catch (err) {
            setError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
        className="h-8 border border-border bg-surface px-2 text-xs font-semibold outline-none focus:border-primary disabled:opacity-60"
        data-testid="task-status-select"
      >
        {TASK_STATUSES.map((s) => (
          <option key={s} value={s}>
            {td(`tstatus_${s}`, s)}
          </option>
        ))}
      </select>
      {error && (
        <span role="alert" className="text-xs text-danger">
          {error}
        </span>
      )}
    </span>
  );
}

/** One line of task info used in lists: code, project, assignee, due date, subtasks count. */
export function TaskMeta({ task }: { task: TaskItem }) {
  const { t, td, lang } = usePrefs();
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
      <bdi className="font-mono">{task.code}</bdi>
      {task.project && <span dir="auto">· {task.project.name}</span>}
      {task.subtasks_total > 0 && (
        <span>
          · <bdi className="tabular-nums">{task.subtasks_done}/{task.subtasks_total}</bdi> {t("tkSubtasks")}
        </span>
      )}
      {(task.priority === "urgent" || task.priority === "high") && <Badge tone={priorityTone(task.priority)}>{td(`ppriority_${task.priority}`, task.priority)}</Badge>}
      {task.due_date && <DueDate iso={task.due_date} overdue={task.overdue} />}
      {task.milestone && <span dir="auto">· ◆ {task.milestone.name}</span>}
      {task.stage?.number != null && (
        <span className="inline-flex items-center gap-1" data-testid="task-stage">
          · <Badge tone="primary">{t("stBadge", { n: task.stage.number, of: task.stage.of, dept: (lang === "ar" && task.stage.department?.name_ar) || task.stage.department?.name || "" })}</Badge>
        </span>
      )}
      {task.ai_agent && (
        <span className="inline-flex items-center gap-1" data-testid="task-ai">
          · 🤖 {(lang === "ar" && task.ai_agent.name_ar) || task.ai_agent.name}
          {task.ai_output && <Badge tone={task.ai_output === "ready" ? "primary" : task.ai_output === "approved" ? "accent" : task.ai_output === "failed" || task.ai_output === "rejected" ? "danger" : "neutral"}>{td(`out_${task.ai_output}`, task.ai_output)}</Badge>}
        </span>
      )}
    </span>
  );
}

/** Search active projects on the server, or "not in a project". */
export function ProjectPicker({ value, onChange }: { value: { id: string; name: string } | null; onChange: (v: { id: string; name: string } | null) => void }) {
  const { t } = usePrefs();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<{ id: string; name: string; code: string }[] | null>(null);
  useEffect(() => {
    if (!open) return;
    const h = setTimeout(() => {
      listProjects({ q: q.trim(), status: "active", sort: "name", limit: 8 })
        .then((p) => setResults(p.items.map((x) => ({ id: x.id, name: x.name, code: x.code }))))
        .catch(() => setResults([]));
    }, 250);
    return () => clearTimeout(h);
  }, [q, open]);

  if (!open)
    return (
      <div className="flex items-center justify-between gap-2 border border-border px-3 py-2" data-testid="project-picker">
        {value ? (
          <span className="font-semibold" dir="auto" data-testid="project-picker-value">
            {value.name}
          </span>
        ) : (
          <Badge>{t("tkNoProject")}</Badge>
        )}
        <Button onClick={() => setOpen(true)} data-testid="project-picker-change">
          {t("pjClientChange")}
        </Button>
      </div>
    );
  return (
    <div className="border border-border p-2" data-testid="project-picker">
      <input
        type="search"
        aria-label={t("tkProject")}
        aria-controls={`${id}-list`}
        placeholder={t("pjSearch")}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        className={inputClass}
        data-testid="project-picker-search"
      />
      <ul id={`${id}-list`} role="listbox" aria-label={t("tkProject")} className="mt-2 grid max-h-56 gap-1 overflow-auto">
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
          >
            {t("tkNoProject")}
          </button>
        </li>
        {results?.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              role="option"
              aria-selected={value?.id === p.id}
              onClick={() => {
                onChange({ id: p.id, name: p.name });
                setOpen(false);
              }}
              className="flex w-full items-center justify-between gap-2 px-2 py-1.5 text-start text-sm hover:bg-surface-2"
              data-testid="project-picker-option"
            >
              <span className="font-semibold" dir="auto">
                {p.name}
              </span>
              <bdi className="font-mono text-xs text-muted">{p.code}</bdi>
            </button>
          </li>
        ))}
        {results?.length === 0 && <li className="px-2 py-1.5 text-sm text-muted">{t("pjNoResults")}</li>}
      </ul>
    </div>
  );
}

/** Create (no `initial`) or edit a task. A subtask is created on its parent's page. */
export function TaskForm({
  initial,
  presetProject,
  onSaved,
  onCancel,
}: {
  initial?: TaskDetail;
  presetProject?: { id: string; name: string };
  onSaved: (t: TaskDetail) => void;
  onCancel: () => void;
}) {
  const { t, td } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const [form, setForm] = useState({
    title: initial?.title ?? "",
    description: initial?.description ?? "",
    status: (initial?.status ?? "todo") as TaskStatus,
    priority: (initial?.priority ?? "normal") as ProjectPriority,
    due_date: initial?.due_date ?? "",
    assignee_user_id: initial?.assignee?.id ?? "",
    milestone_id: initial?.milestone?.id ?? "",
  });
  const [project, setProject] = useState<{ id: string; name: string } | null>(initial ? initial.project : presetProject ?? null);
  const [users, setUsers] = useState<UserItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);
  const isSubtask = Boolean(initial?.parent);

  useEffect(() => {
    listUsers().then(setUsers).catch(() => setUsers([]));
  }, []);
  // Phase 12.2: the chosen project's milestones
  const [milestones, setMilestones] = useState<{ pid: string; items: { id: string; title: string }[] } | null>(null);
  const pid = isSubtask ? null : project?.id ?? null;
  useEffect(() => {
    if (!pid) return;
    let alive = true;
    getProject(pid)
      .then((p) => alive && setMilestones({ pid, items: p.milestones.map((m) => ({ id: m.id, title: m.title })) }))
      .catch(() => alive && setMilestones({ pid, items: [] }));
    return () => {
      alive = false;
    };
  }, [pid]);
  const msOptions = pid && milestones?.pid === pid ? milestones.items : [];
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setError(null);
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: TaskInput = {
      title: form.title.trim(),
      description: form.description.trim() || null,
      status: form.status,
      priority: form.priority,
      due_date: form.due_date || null,
      assignee_user_id: form.assignee_user_id || null,
    };
    if (!isSubtask) {
      body.project_id = project?.id ?? null;
      body.milestone_id = project && msOptions.some((m) => m.id === form.milestone_id) ? form.milestone_id : null;
    }
    try {
      onSaved(initial ? await updateTask(initial.id, body) : await createTask(body));
    } catch (err) {
      const field = err instanceof ApiError && typeof err.detail?.field === "string" ? err.detail.field : undefined;
      setError({ text: err instanceof ApiError && err.status === 422 && !err.code ? t("err_validation") : errorText(err), field });
    } finally {
      setBusy(false);
    }
  }

  const people = (users ?? []).filter((u) => u.is_active || u.id === initial?.assignee?.id);
  const me = session.status === "authenticated" ? session.me.id : null;

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="task-form" noValidate>
      <Field label={t("tkTaskTitle")}>
        <input name="title" dir="auto" required maxLength={200} value={form.title} onChange={set("title")} className={inputClass + (error?.field === "title" ? " !border-danger" : "")} />
      </Field>
      {!isSubtask && (
        <div className="grid gap-1.5">
          <span className="text-sm font-semibold">{t("tkProject")}</span>
          <ProjectPicker
            value={project}
            onChange={(p) => {
              setProject(p);
              setForm((f) => ({ ...f, milestone_id: "" }));
              setError(null);
            }}
          />
        </div>
      )}
      {!isSubtask && msOptions.length > 0 && (
        <Field label={t("tkMilestone")}>
          <select name="milestone_id" value={form.milestone_id} onChange={set("milestone_id")} className={inputClass + (error?.field === "milestone_id" ? " !border-danger" : "")} data-testid="task-milestone">
            <option value="">{t("tkNoMilestone")}</option>
            {msOptions.map((m) => (
              <option key={m.id} value={m.id}>
                {m.title}
              </option>
            ))}
          </select>
        </Field>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("tkAssignee")}>
          <div className="flex gap-2">
            <select name="assignee_user_id" value={form.assignee_user_id} onChange={set("assignee_user_id")} className={`${inputClass} min-w-0 flex-1`} disabled={users === null}>
              <option value="">{t("tkUnassigned")}</option>
              {people.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name}
                </option>
              ))}
            </select>
            {me && form.assignee_user_id !== me && (
              <Button onClick={() => setForm((f) => ({ ...f, assignee_user_id: me }))} data-testid="task-assign-me">
                {t("tkAssignMe")}
              </Button>
            )}
          </div>
        </Field>
        <Field label={t("tkDue")}>
          <input name="due_date" type="date" dir="ltr" value={form.due_date} onChange={set("due_date")} className={inputClass} />
        </Field>
        <Field label={t("tkPriority")}>
          <select name="priority" value={form.priority} onChange={set("priority")} className={inputClass}>
            {PROJECT_PRIORITIES.map((x) => (
              <option key={x} value={x}>
                {td(`ppriority_${x}`, x)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("tkStatus")}>
          <select name="status" value={form.status} onChange={set("status")} className={inputClass}>
            {TASK_STATUSES.map((x) => (
              <option key={x} value={x}>
                {td(`tstatus_${x}`, x)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field label={t("tkDescription")}>
        <textarea name="description" dir="auto" rows={3} maxLength={5000} value={form.description} onChange={set("description")} className={`${inputClass} h-auto py-2`} />
      </Field>
      {error && (
        <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
          {error.text}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !form.title.trim()} data-testid="task-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
