"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Guard } from "@/components/shell/app-shell";
import { TaskForm, TaskMeta, TaskStatusSelect, taskStatusTone } from "@/components/tasks/task-form";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { HandoutDialog } from "@/components/tasks/handout";
import { useApi } from "@/hooks/use-api";
import { listTasks, PROJECT_PRIORITIES, TASK_STATUSES, type TaskItem, type TaskPage, type TaskQuery } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const PAGE_SIZE = 25;
const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";

function TasksPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const canManage = session.can("tasks.manage");
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [view, setView] = useState<"list" | "board">("list");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState<TaskQuery>({ sort: "due", status: "open", offset: 0 });
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setQuery((q) => (q.q === search.trim() ? q : { ...q, q: search.trim(), offset: 0 })), 300);
    return () => clearTimeout(id);
  }, [search]);

  // The board shows every status in its own column, so it ignores the status filter and loads up to 200.
  const effective: TaskQuery = { ...query, assignee: scope === "mine" ? "me" : query.assignee, ...(view === "board" ? { status: "", offset: 0, limit: 200 } : { limit: PAGE_SIZE }) };
  const key = JSON.stringify(effective);
  const load = useCallback(() => listTasks(JSON.parse(key) as TaskQuery), [key]);
  const { state, reload } = useApi(load);
  const [last, setLast] = useState<TaskPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const set = (k: keyof TaskQuery) => (e: { target: { value: string } }) => setQuery((q) => ({ ...q, [k]: e.target.value, offset: 0 }));
  const n = (v: number) => formatNumber(lang, v);
  const filtered = Boolean(query.q || (query.status && query.status !== "open") || query.priority || query.due || query.project_id);
  const refresh = () => void reload();
  const [handout, setHandout] = useState(false);

  const emptyText = filtered ? t("tkNoResults") : scope === "mine" ? t("tkEmptyMine") : t("tkEmpty");

  const row = (task: TaskItem) => (
    <tr key={task.id} className="border-b border-border last:border-0 hover:bg-surface-2">
      <td className="px-4 py-3">
        <Link href={`/tasks/${task.id}`} dir="auto" className={`font-semibold hover:text-primary hover:underline ${task.status === "done" ? "text-muted line-through" : ""}`} data-testid="task-link">
          {task.title}
        </Link>
        <div className="mt-0.5">
          <TaskMeta task={task} />
        </div>
      </td>
      <td className="px-4 py-3">{task.assignee?.full_name ?? <span className="text-muted">{t("tkUnassigned")}</span>}</td>
      <td className="px-4 py-3">
        {canManage ? <TaskStatusSelect task={task} onSaved={refresh} /> : <Badge tone={taskStatusTone(task.status)}>{td(`tstatus_${task.status}`, task.status)}</Badge>}
      </td>
    </tr>
  );

  return (
    <>
      <PageHeader
        title={t("tkTitle")}
        subtitle={t("tkSubtitle")}
        action={
          canManage ? (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setHandout(true)} data-testid="handout-open">
                {t("hoButton")}
              </Button>
              <Button variant="primary" onClick={() => setCreating(true)} data-testid="task-new">
                + {t("tkNew")}
              </Button>
            </div>
          ) : (
            <Badge>{t("readOnly")}</Badge>
          )
        }
      />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex border border-border" role="group" aria-label={t("tkTitle")}>
          {(["mine", "all"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={scope === v} onClick={() => { setScope(v); setQuery((q) => ({ ...q, offset: 0 })); }} className={`h-9 px-4 text-sm font-semibold ${scope === v ? "bg-primary text-white" : "hover:bg-surface-2"}`} data-testid={`task-scope-${v}`}>
              {v === "mine" ? t("tkMine") : t("tkAll")}
            </button>
          ))}
        </div>
        <div className="inline-flex border border-border" role="group" aria-label={t("tkBoard")}>
          {(["list", "board"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)} className={`h-9 px-4 text-sm font-semibold ${view === v ? "bg-navy text-white" : "hover:bg-surface-2"}`} data-testid={`task-view-${v}`}>
              {v === "list" ? t("tkList") : t("tkBoard")}
            </button>
          ))}
        </div>
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("tkSearch")} aria-label={t("tkSearch")} className={`${selectClass} w-full max-w-sm`} data-testid="task-search" />
        {view === "list" && (
          <select value={query.status ?? ""} onChange={set("status")} aria-label={t("tkStatus")} className={selectClass} data-testid="task-filter-status">
            <option value="open">{t("tkOpenOnly")}</option>
            <option value="">{t("tkAllStatuses")}</option>
            {TASK_STATUSES.map((s) => (
              <option key={s} value={s}>
                {td(`tstatus_${s}`, s)}
              </option>
            ))}
          </select>
        )}
        <select value={query.due ?? ""} onChange={set("due")} aria-label={t("tkDue")} className={selectClass} data-testid="task-filter-due">
          <option value="">{t("tkAnyDue")}</option>
          <option value="overdue">{t("tkDueOverdue")}</option>
          <option value="today">{t("tkDueToday")}</option>
          <option value="week">{t("tkDueWeek")}</option>
        </select>
        <select value={query.priority ?? ""} onChange={set("priority")} aria-label={t("tkPriority")} className={selectClass} data-testid="task-filter-priority">
          <option value="">{t("tkAllPriorities")}</option>
          {PROJECT_PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {td(`ppriority_${p}`, p)}
            </option>
          ))}
        </select>
        <select value={query.project_id ?? ""} onChange={set("project_id")} aria-label={t("tkProject")} className={selectClass} data-testid="task-filter-project">
          <option value="">{t("tkAllProjects")}</option>
          <option value="none">{t("tkNoProject")}</option>
        </select>
        <select value={query.sort} onChange={set("sort")} aria-label="sort" className={selectClass} data-testid="task-sort">
          <option value="due">{t("tkSortDue")}</option>
          <option value="priority">{t("tkSortPriority")}</option>
          <option value="recent">{t("tkSortRecent")}</option>
          <option value="title">{t("tkSortTitle")}</option>
        </select>
      </div>

      {state.kind === "loading" && !data && <Skeleton className="h-80 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={refresh} />}
      {data && view === "list" && (
        <Card className={`p-0 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`}>
          {data.total === 0 ? (
            <p className="p-8 text-center text-sm text-muted" data-testid="tasks-empty">
              {emptyText}
            </p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm" data-testid="tasks-list">
                  <thead>
                    <tr className="label border-b border-border bg-surface-2">
                      <th className="px-4 py-2.5 text-start font-semibold">{t("tkTaskTitle")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("tkAssignee")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("tkStatus")}</th>
                    </tr>
                  </thead>
                  <tbody>{data.items.map(row)}</tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
                <span className="text-muted tabular-nums" data-testid="tasks-range">
                  {t("clShowing", { from: n(data.offset + 1), to: n(data.offset + data.items.length), total: n(data.total) })}
                </span>
                <div className="flex gap-2">
                  <Button disabled={data.offset === 0} onClick={() => setQuery((q) => ({ ...q, offset: Math.max(0, (q.offset ?? 0) - PAGE_SIZE) }))}>
                    {t("clPrev")}
                  </Button>
                  <Button disabled={data.offset + data.items.length >= data.total} onClick={() => setQuery((q) => ({ ...q, offset: (q.offset ?? 0) + PAGE_SIZE }))}>
                    {t("clNext")}
                  </Button>
                </div>
              </div>
            </>
          )}
        </Card>
      )}
      {data && view === "board" && (
        <div className={`grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`} data-testid="task-board">
          {TASK_STATUSES.map((s) => {
            const items = data.items.filter((x) => x.status === s);
            return (
              <section key={s} className="min-w-0 border border-border bg-surface-2" aria-labelledby={`tcol-${s}`} data-testid={`task-col-${s}`}>
                <header className="flex items-center justify-between gap-2 border-b border-border p-3">
                  <h2 id={`tcol-${s}`} className="text-sm font-semibold">
                    {td(`tstatus_${s}`, s)}
                  </h2>
                  <Badge tone={taskStatusTone(s)}>{n(items.length)}</Badge>
                </header>
                <div className="grid gap-2 p-2">
                  {items.length === 0 && <p className="p-2 text-center text-xs text-muted">{t("tkColumnEmpty")}</p>}
                  {items.map((task) => (
                    <div key={task.id} className="grid gap-2 border border-border bg-surface p-3" data-testid="task-card">
                      <Link href={`/tasks/${task.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline">
                        {task.title}
                      </Link>
                      <TaskMeta task={task} />
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="text-muted">{task.assignee?.full_name ?? t("tkUnassigned")}</span>
                        {canManage && <TaskStatusSelect task={task} onSaved={refresh} />}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}

      <Dialog title={t("tkNew")} open={creating} onClose={() => setCreating(false)} testId="task-dialog" wide>
        <TaskForm
          onCancel={() => setCreating(false)}
          onSaved={(task) => {
            setCreating(false);
            router.push(`/tasks/${task.id}`);
          }}
        />
      </Dialog>
      <HandoutDialog open={handout} onClose={() => setHandout(false)} onDone={refresh} />
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <TasksPage />
    </Guard>
  );
}
