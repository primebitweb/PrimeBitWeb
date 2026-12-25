"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DueDate, priorityTone, ProgressBar, ProjectForm, projectStatusTone } from "@/components/projects/project-form";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { listProjects, PROJECT_STATUSES, PROJECT_TYPES, type ProjectPage, type ProjectQuery } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const PAGE_SIZE = 25;
const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";

function ProjectsPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const canManage = session.can("projects.manage");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState<ProjectQuery>({ sort: "due", status: "active", offset: 0 });
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setQuery((q) => (q.q === search.trim() ? q : { ...q, q: search.trim(), offset: 0 })), 300);
    return () => clearTimeout(id);
  }, [search]);
  const load = useCallback(() => listProjects({ ...query, limit: PAGE_SIZE }), [query]);
  const { state, reload } = useApi(load);
  const [last, setLast] = useState<ProjectPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const set = (k: keyof ProjectQuery) => (e: { target: { value: string } }) => setQuery((q) => ({ ...q, [k]: e.target.value, offset: 0 }));
  const n = (v: number) => formatNumber(lang, v);
  const filtered = Boolean(query.q || (query.status && query.status !== "active") || query.type || query.due || query.client_id);

  return (
    <>
      <PageHeader
        title={t("pjTitle")}
        subtitle={t("pjSubtitle")}
        action={
          canManage ? (
            <Button variant="primary" onClick={() => setCreating(true)} data-testid="project-new">
              + {t("pjNew")}
            </Button>
          ) : (
            <Badge>{t("readOnly")}</Badge>
          )
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("pjSearch")}
          aria-label={t("pjSearch")}
          className={`${selectClass} w-full max-w-sm`}
          data-testid="project-search"
        />
        <select value={query.status ?? ""} onChange={set("status")} aria-label={t("pjStatus")} className={selectClass} data-testid="project-filter-status">
          <option value="active">{t("pjActiveOnly")}</option>
          <option value="">{t("pjAllStatuses")}</option>
          {PROJECT_STATUSES.map((s) => (
            <option key={s} value={s}>
              {td(`pstatus_${s}`, s)}
            </option>
          ))}
        </select>
        <select value={query.due ?? ""} onChange={set("due")} aria-label={t("pjDue")} className={selectClass} data-testid="project-filter-due">
          <option value="">{t("pjAnyDue")}</option>
          <option value="overdue">{t("pjDueOverdue")}</option>
          <option value="week">{t("pjDueWeek")}</option>
        </select>
        <select value={query.type ?? ""} onChange={set("type")} aria-label={t("pjType")} className={selectClass} data-testid="project-filter-type">
          <option value="">{t("pjAllTypes")}</option>
          {PROJECT_TYPES.map((x) => (
            <option key={x} value={x}>
              {td(`ptype_${x}`, x)}
            </option>
          ))}
        </select>
        <select value={query.client_id ?? ""} onChange={set("client_id")} aria-label={t("pjClient")} className={selectClass} data-testid="project-filter-client">
          <option value="">{t("pjAllClients")}</option>
          <option value="none">{t("pjInternal")}</option>
        </select>
        <select value={query.sort} onChange={set("sort")} aria-label="sort" className={selectClass} data-testid="project-sort">
          <option value="due">{t("pjSortDue")}</option>
          <option value="priority">{t("pjSortPriority")}</option>
          <option value="recent">{t("pjSortRecent")}</option>
          <option value="name">{t("pjSortName")}</option>
        </select>
      </div>

      {state.kind === "loading" && !data && <Skeleton className="h-80 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {data && (
        <Card className={`p-0 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`}>
          {data.total === 0 ? (
            <div className="p-8 text-center text-sm text-muted" data-testid="projects-empty">
              <p>{filtered ? t("pjNoResults") : t("pjEmpty")}</p>
              {!filtered && canManage && (
                <Button variant="primary" className="mt-4" onClick={() => setCreating(true)}>
                  + {t("pjNew")}
                </Button>
              )}
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[880px] text-sm" data-testid="projects-list">
                  <thead>
                    <tr className="label border-b border-border bg-surface-2">
                      <th className="px-4 py-2.5 text-start font-semibold">{t("pjName")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("pjClient")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("pjStatus")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("pjDue")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("pjProgress")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("pjManager")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((p) => (
                      <tr key={p.id} className="border-b border-border last:border-0 hover:bg-surface-2">
                        <td className="px-4 py-3">
                          <Link href={`/projects/${p.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline" data-testid="project-link">
                            {p.name}
                          </Link>
                          <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
                            <bdi className="font-mono">{p.code}</bdi> · {td(`ptype_${p.type}`, p.type)}
                            {(p.priority === "urgent" || p.priority === "high") && <Badge tone={priorityTone(p.priority)}>{td(`ppriority_${p.priority}`, p.priority)}</Badge>}
                          </p>
                        </td>
                        <td className="px-4 py-3">
                          {p.client ? (
                            <Link href={`/clients/${p.client.id}`} dir="auto" className="hover:text-primary hover:underline">
                              {p.client.name}
                            </Link>
                          ) : (
                            <span className="text-muted">{t("pjInternal")}</span>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone={projectStatusTone(p.status)}>{td(`pstatus_${p.status}`, p.status)}</Badge>
                        </td>
                        <td className="px-4 py-3">
                          <DueDate iso={p.due_date} overdue={p.overdue} />
                        </td>
                        <td className="px-4 py-3">
                          <ProgressBar value={p.progress} />
                        </td>
                        <td className="px-4 py-3">{p.manager?.full_name ?? <span className="text-muted">—</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
                <span className="text-muted tabular-nums" data-testid="projects-range">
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

      <Dialog title={t("pjNew")} open={creating} onClose={() => setCreating(false)} testId="project-dialog" wide>
        <ProjectForm
          onCancel={() => setCreating(false)}
          onSaved={(p) => {
            setCreating(false);
            router.push(`/projects/${p.id}`);
          }}
        />
      </Dialog>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ProjectsPage />
    </Guard>
  );
}
