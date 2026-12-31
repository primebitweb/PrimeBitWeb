"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { AiWorkCard } from "@/components/tasks/ai-work";
import { IconChevron } from "@/components/icons";
import { DueDate } from "@/components/projects/project-form";
import { TaskForm, taskStatusTone } from "@/components/tasks/task-form";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type AuditEntry, createTask, deleteTask, getAuditPage, getTask, type Subtask, TASK_STATUSES, type TaskDetail as Task, type TaskStatus, updateTask } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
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

function History({ task, version }: { task: Task; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "task.", { type: "task", id: task.id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [task.id, version, session]);
  if (!session.can("audit.read")) return null;
  const field = (f: string) => td(`cfield_${f}`, td(`field_${f}`, f));
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-20 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("deptNoHistory")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="task-history">
          {(all ? items : items.slice(0, HISTORY_SHOWN)).map((e) => {
            const changes = (e.details.changes ?? {}) as Record<string, unknown[]>;
            const status = changes.status as string[] | undefined;
            return (
              <li key={e.id} className="py-2.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold">{td(`act_${e.action}`, e.action)}</span>
                  <span className="text-xs text-muted">
                    <bdi>{e.actor_label}</bdi> · <bdi>{formatDateTime(lang, e.occurred_at)}</bdi>
                  </span>
                </div>
                {status ? (
                  <p className="mt-1 text-xs text-muted">
                    {td(`tstatus_${status[0]}`, status[0])} {lang === "ar" ? "←" : "→"} {td(`tstatus_${status[1]}`, status[1])}
                  </p>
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
        <button type="button" onClick={() => setAll((v) => !v)} className="mt-2 text-sm font-semibold text-primary hover:underline">
          {all ? t("showLess") : t("showMore")}
        </button>
      )}
    </Card>
  );
}

function Subtasks({ task, canManage, onChanged }: { task: Task; canManage: boolean; onChanged: () => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Subtask | null>(null);
  const [ticking, setTicking] = useState<Record<string, boolean>>({});

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onChanged();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function toggle(s: Subtask) {
    const done = s.status !== "done";
    setTicking((x) => ({ ...x, [s.id]: done }));
    await run(() => updateTask(s.id, { status: done ? "done" : "todo" }));
    setTicking((x) => {
      const next = { ...x };
      delete next[s.id];
      return next;
    });
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => createTask({ title: title.trim(), parent_task_id: task.id }))) setTitle("");
  }

  const subs = task.subtasks;
  const doneCount = subs.filter((s) => s.status === "done").length;
  return (
    <Card
      title={t("tkSubtasks")}
      id="subtasks-title"
      action={subs.length > 0 && <bdi className="text-sm tabular-nums text-muted" data-testid="subtasks-count">{doneCount}/{subs.length}</bdi>}
    >
      {subs.length === 0 && <p className="mb-3 text-sm text-muted">{t("tkNoSubtasks")}</p>}
      {subs.length > 0 && (
        <ul className="mb-3 divide-y divide-border border border-border" data-testid="subtask-list">
          {subs.map((s) => {
            const done = ticking[s.id] ?? s.status === "done";
            return (
              <li key={s.id} className="flex flex-wrap items-center gap-3 px-3 py-2.5">
                <input type="checkbox" checked={done} disabled={!canManage || (busy && !(s.id in ticking))} onChange={() => void toggle(s)} aria-label={s.title} className="h-4 w-4 shrink-0 accent-[#1d56f8]" data-testid="subtask-done" />
                <Link href={`/tasks/${s.id}`} dir="auto" className={`min-w-0 flex-1 text-sm hover:text-primary hover:underline ${done ? "text-muted line-through" : "font-semibold"}`}>
                  {s.title}
                </Link>
                {s.status !== "done" && s.status !== "todo" && <Badge tone={taskStatusTone(s.status)}>{td(`tstatus_${s.status}`, s.status)}</Badge>}
                {s.assignee && <span className="text-xs text-muted">{s.assignee.full_name}</span>}
                {s.due_date && <DueDate iso={s.due_date} overdue={s.overdue} />}
                {canManage && (
                  <button type="button" disabled={busy} onClick={() => setRemoving(s)} className="px-1 text-xs text-muted hover:text-danger" data-testid="subtask-delete">
                    {t("pjRemove")}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {canManage && (
        <form onSubmit={add} className="flex gap-2" data-testid="subtask-form">
          <input name="subtask_title" dir="auto" maxLength={200} placeholder={t("tkSubtaskTitle")} aria-label={t("tkSubtaskTitle")} value={title} onChange={(e) => { setTitle(e.target.value); setError(null); }} className={`${inputClass} min-w-0 flex-1`} />
          <Button type="submit" variant="primary" disabled={busy || !title.trim()} data-testid="subtask-add">
            {t("tkAddSubtask")}
          </Button>
        </form>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      )}
      <ConfirmDialog
        open={removing !== null}
        title={t("pjRemove")}
        message={t("tkDeleteConfirm", { title: removing?.title ?? "" })}
        confirmLabel={t("pjRemove")}
        danger
        busy={busy}
        onConfirm={() => {
          const s = removing;
          setRemoving(null);
          if (s) void run(() => deleteTask(s.id));
        }}
        onClose={() => setRemoving(null)}
      />
    </Card>
  );
}

export function TaskDetail({ taskId }: { taskId: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const load = useCallback(() => getTask(taskId), [taskId]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [dialog, setDialog] = useState<"edit" | "delete" | "done" | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const canManage = session.can("tasks.manage");

  const back = (
    <Link href="/tasks" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("tkBack")}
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
        <ErrorBox message={state.status === 404 ? t("tkNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const task = state.data;
  const saved = (next: Task) => {
    setData(next);
    setVersion((v) => v + 1);
  };
  const refetch = () => {
    setVersion((v) => v + 1);
    void getTask(task.id).then(setData).catch(() => undefined);
  };
  const openSubs = task.subtasks.filter((s) => s.status !== "done").length;

  async function setStatus(s: TaskStatus) {
    if (s === task.status) return;
    setBusy(true);
    setActionError(null);
    try {
      saved(await updateTask(task.id, { status: s }));
      setDialog(null);
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await deleteTask(task.id);
      router.replace(task.parent ? `/tasks/${task.parent.id}` : "/tasks");
    } catch (err) {
      setDialog(null);
      setActionError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <>
      <div>{back}</div>
      {task.parent && (
        <p className="mb-2 text-sm">
          <span className="text-muted">{t("tkParent")}: </span>
          <Link href={`/tasks/${task.parent.id}`} dir="auto" className="font-semibold text-primary hover:underline" data-testid="task-parent">
            {task.parent.title}
          </Link>
        </p>
      )}
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span dir="auto" data-testid="task-title">
              {task.title}
            </span>
            <span data-testid="task-status">
              <Badge tone={taskStatusTone(task.status)}>{td(`tstatus_${task.status}`, task.status)}</Badge>
            </span>
          </span>
        }
        subtitle={task.code}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => setDialog("edit")} data-testid="task-edit">
                {t("tkEdit")}
              </Button>
              <Button onClick={() => setDialog("delete")} className="text-danger" data-testid="task-delete">
                {t("tkDelete")}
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
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="grid min-w-0 content-start gap-6">
          <Card title={t("tkStatus")} id="status-title">
            <div className="grid grid-cols-2 gap-1.5" role="group" aria-labelledby="status-title" data-testid="task-status-control">
              {TASK_STATUSES.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={!canManage || busy}
                  aria-pressed={task.status === s}
                  onClick={() => (s === "done" && openSubs > 0 ? setDialog("done") : void setStatus(s))}
                  className={`h-9 border px-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${task.status === s ? "border-primary bg-primary text-white" : "border-border hover:bg-surface-2 disabled:opacity-50 disabled:hover:bg-transparent"}`}
                  data-testid={`tstatus-${s}`}
                >
                  {td(`tstatus_${s}`, s)}
                </button>
              ))}
            </div>
            {task.completed_at && <p className="mt-3 text-xs text-muted">{t("tkDoneOn", { date: formatDateTime(lang, task.completed_at) })}</p>}
          </Card>
          <Card title={t("tkDetails")} id="details-title">
            <dl className="grid gap-4 text-sm">
              <Row label={t("tkProject")} testId="task-project">
                {task.project ? (
                  <Link href={`/projects/${task.project.id}`} dir="auto" className="font-semibold text-primary hover:underline">
                    {task.project.name}
                  </Link>
                ) : (
                  <span className="text-muted">{t("tkNoProject")}</span>
                )}
              </Row>
              <Row label={t("tkAssignee")} testId="task-assignee">
                {task.assignee?.full_name ?? <span className="text-muted">{t("tkUnassigned")}</span>}
              </Row>
              <div className="grid grid-cols-2 gap-4">
                <Row label={t("tkDue")} testId="task-due">
                  {task.due_date ? <DueDate iso={task.due_date} overdue={task.overdue} /> : dash}
                </Row>
                <Row label={t("tkPriority")}>{td(`ppriority_${task.priority}`, task.priority)}</Row>
              </div>
              <Row label={t("clAddedBy")}>{task.created_by?.full_name ?? dash}</Row>
            </dl>
          </Card>
        </div>
        <div className="grid min-w-0 content-start gap-6 lg:col-span-2">
          <Card title={t("tkDescription")} id="desc-title">
            {task.description ? (
              <p className="whitespace-pre-line text-sm leading-relaxed" dir="auto" data-testid="task-description">
                {task.description}
              </p>
            ) : (
              <p className="text-sm text-muted">—</p>
            )}
          </Card>
          <AiWorkCard task={task} onTaskChanged={(n) => (n ? saved(n) : refetch())} />
          {!task.parent && <Subtasks task={task} canManage={canManage} onChanged={refetch} />}
        </div>
      </div>
      <div className="mt-6">
        <History task={task} version={version} />
      </div>

      <Dialog title={t("tkEdit")} open={dialog === "edit"} onClose={() => setDialog(null)} testId="task-dialog" wide>
        <TaskForm
          initial={task}
          onCancel={() => setDialog(null)}
          onSaved={(n) => {
            setDialog(null);
            saved(n);
          }}
        />
      </Dialog>
      <ConfirmDialog
        open={dialog === "done"}
        title={td("tstatus_done", "Done")}
        message={t("tkDoneOpen", { n: String(openSubs) })}
        confirmLabel={td("tstatus_done", "Done")}
        busy={busy}
        onConfirm={() => void setStatus("done")}
        onClose={() => setDialog(null)}
      />
      <ConfirmDialog
        open={dialog === "delete"}
        title={t("tkDelete")}
        message={t("tkDeleteConfirm", { title: task.title })}
        confirmLabel={t("tkDelete")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setDialog(null)}
      />
    </>
  );
}
