"use client";

import { RecordMessages } from "@/components/messages/messages";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { IconChevron } from "@/components/icons";
import { DueDate, priorityTone, ProgressBar, ProjectForm, projectStatusTone } from "@/components/projects/project-form";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  addMilestone,
  type AuditEntry,
  deleteMilestone,
  deleteProject,
  getAuditPage,
  getProject,
  type Milestone,
  PROJECT_STATUSES,
  type ProjectDetail as Project,
  type ProjectStatus,
  listTasks,
  type TaskItem,
  updateMilestone,
  updateProject,
} from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";
import { HandoutDialog } from "@/components/tasks/handout";
import { TaskForm, TaskMeta, TaskStatusSelect, taskStatusTone } from "@/components/tasks/task-form";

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

function History({ project, version }: { project: Project; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "project.", { type: "project", id: project.id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [project.id, version, session]);
  if (!session.can("audit.read")) return null;
  const field = (f: string) => td(`cfield_${f}`, td(`field_${f}`, f));
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-20 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("deptNoHistory")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="project-history">
          {(all ? items : items.slice(0, HISTORY_SHOWN)).map((e) => {
            const changes = (e.details.changes ?? {}) as Record<string, unknown[]>;
            const status = changes.status as string[] | undefined;
            return (
              <li key={e.id} className="py-2.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold">
                    {td(`act_${e.action}`, e.action)}
                    {e.details.automatic === true && (
                      <span className="ms-2 text-xs font-normal text-muted" data-testid="history-automatic">
                        {t("pjAutomatic", { because: String(e.details.because ?? "") })}
                      </span>
                    )}
                  </span>
                  <span className="text-xs text-muted">
                    <bdi>{e.actor_label}</bdi> · <bdi>{formatDateTime(lang, e.occurred_at)}</bdi>
                  </span>
                </div>
                {e.action.startsWith("project.milestone") && typeof e.details.title === "string" ? (
                  <p className="mt-1 text-xs text-muted" dir="auto">
                    {e.details.title}
                  </p>
                ) : status ? (
                  <p className="mt-1 text-xs text-muted">
                    {td(`pstatus_${status[0]}`, status[0])} {lang === "ar" ? "←" : "→"} {td(`pstatus_${status[1]}`, status[1])}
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
        <button type="button" onClick={() => setAll((v) => !v)} className="mt-2 text-sm font-semibold text-primary hover:underline" data-testid="history-more">
          {all ? t("showLess") : t("showMore")}
        </button>
      )}
    </Card>
  );
}

function Milestones({ project, canManage, onSaved }: { project: Project; canManage: boolean; onSaved: (p: Project) => void }) {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Milestone | null>(null);
  // Show a tick immediately; the saved project replaces it (or it is undone if saving fails).
  const [ticking, setTicking] = useState<Record<string, boolean>>({});

  async function toggle(m: Milestone) {
    setTicking((x) => ({ ...x, [m.id]: !m.done }));
    await run(() => updateMilestone(project.id, m.id, { done: !m.done }));
    setTicking((x) => {
      const next = { ...x };
      delete next[m.id];
      return next;
    });
  }

  async function run(fn: () => Promise<Project>) {
    setBusy(true);
    setError(null);
    try {
      onSaved(await fn());
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => addMilestone(project.id, { title: title.trim(), due_date: due || null }))) {
      setTitle("");
      setDue("");
    }
  }

  const ms = project.milestones;
  return (
    <Card
      title={t("pjMilestones")}
      id="ms-title"
      action={
        <span className="grid w-44 gap-1">
          <ProgressBar value={project.progress} testId="project-progress" />
          {project.progress_basis && (
            <span className="text-end text-xs text-muted" data-testid="project-progress-basis">
              {project.progress_basis === "tasks"
                ? t("pjProgressTasks", { done: project.tasks_done, total: project.tasks_total })
                : t("pjProgressMilestones", { done: project.milestones_done, total: project.milestones_total })}
            </span>
          )}
        </span>
      }
    >
      <p className="-mt-2 mb-4 text-xs text-muted">{t("pjMilestonesHint")}</p>
      {ms.length === 0 && <p className="mb-4 text-sm text-muted">{t("pjNoMilestones")}</p>}
      {ms.length > 0 && (
        <ol className="mb-4 divide-y divide-border border border-border" data-testid="milestone-list">
          {ms.map((m, i) => (
            <li key={m.id} className="flex flex-wrap items-center gap-3 px-3 py-2.5">
              <input
                type="checkbox"
                checked={ticking[m.id] ?? m.done}
                disabled={!canManage || m.follows_tasks || (busy && !(m.id in ticking))}
                onChange={() => void toggle(m)}
                aria-label={m.title}
                className="h-4 w-4 shrink-0 accent-[#1d56f8]"
                data-testid="milestone-done"
              />
              <span className={`min-w-0 flex-1 text-sm ${(ticking[m.id] ?? m.done) ? "text-muted line-through" : "font-semibold"}`} dir="auto">
                {m.title}
              </span>
              {m.follows_tasks && (
                <span className="text-xs text-muted" data-testid="milestone-tasks">
                  {t("pjMsTasks", { done: m.tasks_done, total: m.tasks_total })}
                </span>
              )}
              {m.due_date && <DueDate iso={m.due_date} overdue={m.overdue} />}
              {canManage && (
                <span className="flex items-center gap-1">
                  <button type="button" disabled={busy || i === 0} onClick={() => void run(() => updateMilestone(project.id, m.id, { move: "up" }))} aria-label={t("pjMoveUp")} title={t("pjMoveUp")} className="grid h-7 w-7 place-items-center border border-border text-xs disabled:opacity-30" data-testid="milestone-up">
                    ↑
                  </button>
                  <button type="button" disabled={busy || i === ms.length - 1} onClick={() => void run(() => updateMilestone(project.id, m.id, { move: "down" }))} aria-label={t("pjMoveDown")} title={t("pjMoveDown")} className="grid h-7 w-7 place-items-center border border-border text-xs disabled:opacity-30" data-testid="milestone-down">
                    ↓
                  </button>
                  <button type="button" disabled={busy} onClick={() => setRemoving(m)} className="px-2 text-xs text-muted hover:text-danger" data-testid="milestone-delete">
                    {t("pjRemove")}
                  </button>
                </span>
              )}
            </li>
          ))}
        </ol>
      )}
      {canManage && (
        <form onSubmit={add} className="grid gap-2 sm:grid-cols-[1fr_11rem_auto]" data-testid="milestone-form">
          <input name="milestone_title" dir="auto" maxLength={200} placeholder={t("pjMilestoneTitle")} aria-label={t("pjMilestoneTitle")} value={title} onChange={(e) => { setTitle(e.target.value); setError(null); }} className={inputClass} />
          <input name="milestone_due" type="date" dir="ltr" aria-label={t("pjMilestoneDue")} value={due} onChange={(e) => setDue(e.target.value)} className={inputClass} />
          <Button type="submit" variant="primary" disabled={busy || !title.trim()} data-testid="milestone-add">
            {t("pjAddMilestone")}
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
        message={t("pjRemoveConfirm", { title: removing?.title ?? "" })}
        confirmLabel={t("pjRemove")}
        danger
        busy={busy}
        onConfirm={() => {
          const m = removing;
          setRemoving(null);
          if (m) void run(() => deleteMilestone(project.id, m.id));
        }}
        onClose={() => setRemoving(null)}
      />
    </Card>
  );
}

function ProjectTasks({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const { t, td } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const [items, setItems] = useState<TaskItem[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [handout, setHandout] = useState(false);
  const load = useCallback(() => {
    listTasks({ project_id: project.id, sort: "due", limit: 100 })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [project.id]);
  const changed = () => {
    load();
    onChanged(); // progress and milestones follow the tasks
  };
  useEffect(() => {
    if (session.can("tasks.read")) load();
  }, [load, session]);
  if (!session.can("tasks.read")) return null;
  const canManage = session.can("tasks.manage");
  return (
    <Card
      title={t("tkProjectTasks")}
      id="project-tasks-title"
      action={
        canManage &&
        project.status !== "cancelled" && (
          <span className="flex flex-wrap gap-2">
            <Button onClick={() => setHandout(true)} data-testid="project-handout">
              {t("pjHandout")}
            </Button>
            <Button onClick={() => setCreating(true)} data-testid="project-new-task">
              + {t("tkNew")}
            </Button>
          </span>
        )
      }
    >
      {items === null && <Skeleton className="h-12 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("tkProjectNoTasks")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="project-tasks">
          {items.map((task) => (
            <li key={task.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <span className="min-w-0">
                <Link href={`/tasks/${task.id}`} dir="auto" className={`font-semibold hover:text-primary hover:underline ${task.status === "done" ? "text-muted line-through" : ""}`}>
                  {task.title}
                </Link>
                <span className="mt-0.5 block">
                  <TaskMeta task={{ ...task, project: null }} />
                </span>
              </span>
              <span className="flex items-center gap-3">
                <span className="text-xs text-muted">{task.assignee?.full_name ?? t("tkUnassigned")}</span>
                {canManage ? <TaskStatusSelect task={task} onSaved={changed} /> : <Badge tone={taskStatusTone(task.status)}>{td(`tstatus_${task.status}`, task.status)}</Badge>}
              </span>
            </li>
          ))}
        </ul>
      )}
      <HandoutDialog open={handout} onClose={() => setHandout(false)} onDone={changed} projectId={project.id} />
      <Dialog title={t("tkNew")} open={creating} onClose={() => setCreating(false)} testId="task-dialog" wide>
        <TaskForm
          presetProject={{ id: project.id, name: project.name }}
          onCancel={() => setCreating(false)}
          onSaved={(task) => {
            setCreating(false);
            router.push(`/tasks/${task.id}`);
          }}
        />
      </Dialog>
    </Card>
  );
}

export function ProjectDetail({ projectId }: { projectId: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const load = useCallback(() => getProject(projectId), [projectId]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [dialog, setDialog] = useState<"edit" | "delete" | "complete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const canManage = session.can("projects.manage");

  const back = (
    <Link href="/projects" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("pjBack")}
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
        <ErrorBox message={state.status === 404 ? t("pjNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const p = state.data;
  const saved = (next: Project) => {
    setData(next);
    setVersion((v) => v + 1);
  };
  const openMilestones = p.milestones_total - p.milestones_done;

  async function setStatus(s: ProjectStatus) {
    if (s === p.status) return;
    setBusy(true);
    setActionError(null);
    try {
      saved(await updateProject(p.id, { status: s }));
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
      await deleteProject(p.id);
      router.replace("/projects");
    } catch (err) {
      setDialog(null);
      setActionError(errorText(err));
      setBusy(false);
    }
  }

  const dateText = (iso: string | null) =>
    iso ? <bdi className="tabular-nums">{new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { day: "numeric", month: "short", year: "numeric" }).format(new Date(`${iso}T12:00:00`))}</bdi> : dash;

  return (
    <>
      <div>{back}</div>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span dir="auto" data-testid="project-name">
              {p.name}
            </span>
            <span data-testid="project-status">
              <Badge tone={projectStatusTone(p.status)}>{td(`pstatus_${p.status}`, p.status)}</Badge>
            </span>
            {(p.priority === "urgent" || p.priority === "high") && <Badge tone={priorityTone(p.priority)}>{td(`ppriority_${p.priority}`, p.priority)}</Badge>}
          </span>
        }
        subtitle={`${p.code} · ${td(`ptype_${p.type}`, p.type)}`}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => setDialog("edit")} data-testid="project-edit">
                {t("pjEdit")}
              </Button>
              <Button
                onClick={() => (p.status === "planning" || p.status === "cancelled" ? setDialog("delete") : setActionError(t("pjCannotDelete")))}
                className="text-danger"
                data-testid="project-delete"
              >
                {t("pjDelete")}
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

      {p.tasks_total > 0 && p.tasks_done === p.tasks_total && openMilestones === 0 && p.status !== "completed" && p.status !== "cancelled" && (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 border border-accent bg-accent-soft p-3 text-sm" data-testid="project-ready">
          <span>{t("pjReadyToClose")}</span>
          {canManage && (
            <Button variant="primary" disabled={busy} onClick={() => void setStatus("completed")} data-testid="project-close-now">
              {t("pjCloseNow")}
            </Button>
          )}
        </div>
      )}
      {p.status === "completed" && p.tasks_done < p.tasks_total && (
        <p className="mb-6 border border-warn bg-warn-soft p-3 text-sm" role="note" data-testid="project-done-open">
          {t("pjDoneButOpen", { n: p.tasks_total - p.tasks_done })}
        </p>
      )}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="grid min-w-0 content-start gap-6">
          <Card title={t("pjStatus")} id="status-title">
            <div className="grid grid-cols-2 gap-1.5" role="group" aria-labelledby="status-title" data-testid="project-status-control">
              {PROJECT_STATUSES.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={!canManage || busy}
                  aria-pressed={p.status === s}
                  onClick={() => (s === "completed" && openMilestones > 0 ? setDialog("complete") : void setStatus(s))}
                  className={`h-9 border px-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${
                    p.status === s ? "border-primary bg-primary text-white" : "border-border hover:bg-surface-2 disabled:opacity-50 disabled:hover:bg-transparent"
                  }`}
                  data-testid={`pstatus-${s}`}
                >
                  {td(`pstatus_${s}`, s)}
                </button>
              ))}
            </div>
            {p.completed_at && <p className="mt-3 text-xs text-muted">{t("pjCompletedOn", { date: formatDateTime(lang, p.completed_at) })}</p>}
          </Card>

          <Card title={t("pjDetails")} id="details-title">
            <dl className="grid gap-4 text-sm">
              <Row label={t("pjClient")} testId="project-client">
                {p.client ? (
                  <Link href={`/clients/${p.client.id}`} dir="auto" className="font-semibold text-primary hover:underline">
                    {p.client.name}
                  </Link>
                ) : (
                  <span className="text-muted">{t("pjInternal")}</span>
                )}
              </Row>
              <div className="grid grid-cols-2 gap-4">
                <Row label={t("pjStart")}>{dateText(p.start_date)}</Row>
                <Row label={t("pjDue")} testId="project-due">
                  <DueDate iso={p.due_date} overdue={p.overdue} />
                </Row>
              </div>
              <Row label={t("pjBudget")} testId="project-budget">
                {p.budget ? <bdi dir="ltr" className="font-semibold tabular-nums">{formatMoney(lang, p.budget, p.currency)}</bdi> : dash}
              </Row>
              <Row label={t("pjPriority")}>{td(`ppriority_${p.priority}`, p.priority)}</Row>
              <Row label={t("pjManager")}>{p.manager?.full_name ?? dash}</Row>
              <Row label={t("pjDepartment")}>{p.department ? (lang === "ar" ? p.department.name_ar : p.department.name_en) : dash}</Row>
              <Row label={t("clAddedBy")}>{p.created_by?.full_name ?? dash}</Row>
            </dl>
          </Card>
        </div>

        <div className="grid min-w-0 content-start gap-6 lg:col-span-2">
          <Milestones project={p} canManage={canManage} onSaved={saved} />
          <ProjectTasks project={p} onChanged={() => void getProject(p.id).then(saved).catch(() => undefined)} />
          <Card title={t("pjDescription")} id="desc-title">
            {p.description ? (
              <p className="whitespace-pre-line text-sm leading-relaxed" dir="auto" data-testid="project-description">
                {p.description}
              </p>
            ) : (
              <p className="text-sm text-muted">—</p>
            )}
          </Card>
        </div>
      </div>

      <div className="mt-6">
        <RecordMessages target={{ project_id: p.id }} kinds={["delivery"]} testId="project-messages" />
      </div>

      <div className="mt-6">
        <History project={p} version={version} />
      </div>

      <Dialog title={t("pjEdit")} open={dialog === "edit"} onClose={() => setDialog(null)} testId="project-dialog" wide>
        <ProjectForm
          initial={p}
          onCancel={() => setDialog(null)}
          onSaved={(n) => {
            setDialog(null);
            saved(n);
          }}
        />
      </Dialog>
      <ConfirmDialog
        open={dialog === "complete"}
        title={td("pstatus_completed", "Completed")}
        message={t("pjCompleteOpen", { n: String(openMilestones) })}
        confirmLabel={td("pstatus_completed", "Completed")}
        busy={busy}
        onConfirm={() => void setStatus("completed")}
        onClose={() => setDialog(null)}
      />
      <ConfirmDialog
        open={dialog === "delete"}
        title={t("pjDelete")}
        message={t("pjDeleteConfirm", { name: p.name })}
        confirmLabel={t("pjDelete")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setDialog(null)}
      />
    </>
  );
}
