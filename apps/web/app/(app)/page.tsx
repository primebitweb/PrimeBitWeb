"use client";

import { Guard } from "@/components/shell/app-shell";
import Link from "next/link";
import { IconAlert, IconBell, IconBot, IconBriefcase, IconBuilding, IconChecklist, IconFolder, IconShield, IconShieldCheck, IconTarget, IconUsers } from "@/components/icons";
import { DueDate, ProgressBar } from "@/components/projects/project-form";
import { TaskMeta } from "@/components/tasks/task-form";
import { RiskBadge, TimeLeft } from "@/components/approvals/approval-form";
import { FollowUpChip } from "@/components/leads/lead-form";
import { BriefCard } from "@/components/agents/brief-card";
import { Badge, Card, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { getDashboard, type DashboardSummary } from "@/lib/api";
import { formatDate, formatNumber, formatRelative } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

function Kpi({ label, value, sub, icon: Icon, tone = "primary", testId }: { label: string; value: string; sub?: string; icon: (p: { className?: string }) => React.ReactNode; tone?: "primary" | "accent" | "warn"; testId: string }) {
  const toneClass = tone === "accent" ? "bg-accent-soft text-accent" : tone === "warn" ? "bg-warn-soft text-warn" : "bg-primary/10 text-primary";
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <div className="flex items-start justify-between gap-3">
        <p className="label">{label}</p>
        <span className={`grid h-8 w-8 place-items-center ${toneClass}`}>
          <Icon className="h-4 w-4" />
        </span>
      </div>
      <p className="mt-2 text-3xl font-semibold tabular-nums tracking-tight" data-testid={testId}>
        {value}
      </p>
      {sub && <p className="mt-1 text-xs text-muted">{sub}</p>}
    </div>
  );
}

function greetingKey(h: number) {
  return h < 12 ? "greetingMorning" : h < 17 ? "greetingAfternoon" : "greetingEvening";
}

function DashboardBody({ d }: { d: DashboardSummary }) {
  const { t, td, lang } = usePrefs();
  const n = (x: number) => formatNumber(lang, x);
  const deptName = (key: string) => {
    const dep = d.departments?.find((x) => x.key === key);
    return dep ? (lang === "ar" ? dep.name_ar : dep.name_en) : key;
  };
  const maxAgents = Math.max(1, ...(d.departments ?? []).map((x) => x.agent_count));

  return (
    <>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {d.agents && (
          <Kpi testId="kpi-agents" icon={IconBot} label={t("kpiAgents")} value={n(d.agents.total)} sub={Object.entries(d.agents.by_status).map(([s, c]) => `${n(c)} ${td(`status_${s}`, s)}`).join(" · ")} />
        )}
        {d.clients && (
          <Kpi testId="kpi-clients" tone="accent" icon={IconBriefcase} label={t("kpiClients")} value={n(d.clients.by_status.active ?? 0)} sub={`${t("ofTotal", { n: n(d.clients.total) })} · ${t("clNew30", { n: n(d.clients.new_last_30_days) })}`} />
        )}
        {d.leads && (
          <Kpi
            testId="kpi-leads"
            icon={IconTarget}
            tone={d.leads.follow_ups_overdue > 0 ? "warn" : "primary"}
            label={t("kpiLeads")}
            value={n(d.leads.open)}
            sub={t("ldDueCount", { overdue: n(d.leads.follow_ups_overdue), today: n(d.leads.follow_ups_today) })}
          />
        )}
        {d.approvals && (
          <Kpi
            testId="kpi-approvals"
            icon={IconShieldCheck}
            tone={d.approvals.pending > 0 ? "warn" : "accent"}
            label={t("kpiApprovals")}
            value={n(d.approvals.pending)}
            sub={t("apKpiSub", { high: n(d.approvals.high_risk), soon: n(d.approvals.expiring_24h) })}
          />
        )}
        {d.my_tasks && (
          <Kpi
            testId="kpi-my-tasks"
            icon={IconChecklist}
            tone={d.my_tasks.overdue > 0 ? "warn" : "accent"}
            label={t("kpiMyTasks")}
            value={n(d.my_tasks.open)}
            sub={t("tkKpiSub", { overdue: n(d.my_tasks.overdue), today: n(d.my_tasks.due_today) })}
          />
        )}
        {d.projects && (
          <Kpi
            testId="kpi-projects"
            icon={IconFolder}
            tone={d.projects.overdue > 0 ? "warn" : "primary"}
            label={t("kpiProjects")}
            value={n(d.projects.active)}
            sub={t("pjKpiSub", { overdue: n(d.projects.overdue), week: n(d.projects.due_this_week) })}
          />
        )}
        {d.departments && <Kpi testId="kpi-departments" icon={IconBuilding} label={t("kpiDepartments")} value={n(d.departments.filter((x) => x.is_active).length)} />}
        {d.users && <Kpi testId="kpi-users" icon={IconUsers} tone="accent" label={t("kpiUsers")} value={n(d.users.active)} sub={t("ofTotal", { n: n(d.users.total) })} />}
        <Link href="/notifications" className="block rounded-lg outline-none transition hover:-translate-y-px focus-visible:ring-2 focus-visible:ring-primary" data-testid="kpi-notifications-link">
          <Kpi testId="kpi-notifications" icon={IconBell} tone="accent" label={t("kpiNotifications")} value={n(d.unread_notifications)} />
        </Link>
      </div>

      {d.brief && <BriefCard brief={d.brief} />}

      {d.leads && (d.leads.due.length > 0 || d.leads.open > 0) && (
        <Card
          title={t("ldDueTitle")}
          id="due-title"
          className="mt-6"
          action={
            <Link href="/leads" className="text-sm font-semibold text-primary hover:underline">
              {t("navLeads")}
            </Link>
          }
        >
          {d.leads.due.length === 0 ? (
            <p className="text-sm text-muted" data-testid="due-empty">
              {t("ldDueEmpty")}
            </p>
          ) : (
            <ul className="divide-y divide-border text-sm" data-testid="due-list">
              {d.leads.due.map((x) => (
                <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <span className="min-w-0">
                    <Link href={`/leads/${x.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline">
                      {x.name}
                    </Link>
                    {x.next_follow_up_note && (
                      <span className="text-muted" dir="auto">
                        {" "}
                        — {x.next_follow_up_note}
                      </span>
                    )}
                  </span>
                  <FollowUpChip iso={x.next_follow_up_at} />
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {d.approvals && d.approvals.pending > 0 && (
        <Card
          title={t("apNextTitle")}
          id="approvals-next-title"
          className="mt-6 border-warn"
          action={
            <Link href="/approvals" className="text-sm font-semibold text-primary hover:underline">
              {t("navApprovals")}
            </Link>
          }
        >
          <ul className="divide-y divide-border text-sm" data-testid="approvals-next">
            {d.approvals.next.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <span className="min-w-0">
                  <Link href={`/approvals/${a.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline">
                    {a.title}
                  </Link>
                  <span className="ms-2 text-xs text-muted">{td(`perm_${a.action}`, a.action)}</span>
                </span>
                <span className="flex items-center gap-2 text-xs">
                  <RiskBadge risk={a.risk} />
                  <TimeLeft iso={a.expires_at} />
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {d.my_tasks && (
        <Card
          title={t("tkMyNextTitle")}
          id="my-tasks-title"
          className="mt-6"
          action={
            <Link href="/tasks" className="text-sm font-semibold text-primary hover:underline">
              {t("navTasks")}
            </Link>
          }
        >
          {d.my_tasks.next.length === 0 ? (
            <p className="text-sm text-muted" data-testid="my-tasks-empty">
              {t("tkMyNextEmpty")}
            </p>
          ) : (
            <ul className="divide-y divide-border text-sm" data-testid="my-tasks-list">
              {d.my_tasks.next.map((task) => (
                <li key={task.id} className="py-2.5">
                  <Link href={`/tasks/${task.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline">
                    {task.title}
                  </Link>
                  <span className="mt-0.5 block">
                    <TaskMeta task={task} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {d.projects && d.projects.active > 0 && (
        <Card
          title={t("pjDueSoonTitle")}
          id="projects-due-title"
          className="mt-6"
          action={
            <Link href="/projects" className="text-sm font-semibold text-primary hover:underline">
              {t("navProjects")}
            </Link>
          }
        >
          {d.projects.due_soon.length === 0 ? (
            <p className="text-sm text-muted" data-testid="projects-due-empty">
              {t("pjDueSoonEmpty")}
            </p>
          ) : (
            <ul className="divide-y divide-border text-sm" data-testid="projects-due-list">
              {d.projects.due_soon.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                  <span className="min-w-0">
                    <Link href={`/projects/${p.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline">
                      {p.name}
                    </Link>
                    {p.client && (
                      <span className="text-muted" dir="auto">
                        {" "}
                        — {p.client.name}
                      </span>
                    )}
                  </span>
                  <span className="flex items-center gap-3">
                    <ProgressBar value={p.progress} />
                    <DueDate iso={p.due_date} overdue={p.overdue} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-3">
        {d.agents && (
          <Card title={t("agentsTitle")} id="agents-title" className="xl:col-span-2">
            <p className="-mt-2 mb-4 text-sm text-muted">{t("agentsHint")}</p>
            <div className="-mx-5 overflow-x-auto">
              <table className="w-full min-w-[560px] text-sm" data-testid="agents-table">
                <thead>
                  <tr className="label border-y border-border bg-surface-2 text-start">
                    <th className="px-5 py-2 text-start font-semibold">{t("colEmployee")}</th>
                    <th className="px-3 py-2 text-start font-semibold">{t("colDepartment")}</th>
                    <th className="px-3 py-2 text-start font-semibold">{t("colStatus")}</th>
                    <th className="px-5 py-2 text-start font-semibold">{t("colModel")}</th>
                  </tr>
                </thead>
                <tbody>
                  {d.agents.items.map((a) => (
                    <tr key={a.key} className="border-b border-border last:border-0">
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-3">
                          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-sidebar text-xs font-bold text-mint">{a.avatar_initials}</span>
                          <div>
                            <Link href={`/agents/${a.key}`} className="font-semibold hover:text-primary hover:underline">{lang === "ar" ? a.name_ar ?? a.name : a.name}</Link>
                            <p className="text-xs text-muted">{lang === "ar" ? a.job_title_ar ?? a.job_title : a.job_title}</p>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-3 text-muted">{deptName(a.department_key)}</td>
                      <td className="px-3 py-3">
                        <Badge tone={a.status === "active" ? "accent" : a.status === "paused" ? "warn" : "neutral"}>{td(`status_${a.status}`, a.status)}</Badge>
                      </td>
                      <td className="px-5 py-3 text-muted">{a.model_configured ? t("modelConnected") : t("modelNotConnected")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        {d.departments && (
          <Card
            title={t("departmentsTitle")}
            id="departments-title"
            action={
              <Link href="/departments" className="text-sm font-semibold text-primary hover:underline">
                {t("viewAll")}
              </Link>
            }
          >
            <ul className="grid gap-3" data-testid="departments-list">
              {d.departments.map((x) => (
                <li key={x.key}>
                  <div className="flex items-baseline justify-between gap-3 text-sm">
                    <Link href={`/departments/${x.key}`} className={`font-semibold hover:text-primary ${x.is_active ? "" : "text-muted line-through"}`}>
                      {lang === "ar" ? x.name_ar : x.name_en}
                    </Link>
                    <span className="shrink-0 text-xs text-muted tabular-nums">{t("employeesCount", { n: n(x.agent_count) })}</span>
                  </div>
                  <div className="mt-1.5 h-1.5 rounded-full bg-surface-2">
                    <div className="h-1.5 rounded-full bg-primary" style={{ width: `${(x.agent_count / maxAgents) * 100}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-3">
        {d.security && (
          <Card title={t("securityTitle")} id="security-title">
            <dl className="grid grid-cols-2 gap-4">
              {[
                ["kpiSignIns", d.security.sign_ins, "sec-signins"],
                ["kpiFailed", d.security.failed_sign_ins, "sec-failed"],
                ["activeSessions", d.security.active_sessions, "sec-sessions"],
                ["lockedAccounts", d.security.locked_accounts_now, "sec-locked"],
              ].map(([k, v, id]) => (
                <div key={k as string}>
                  <dt className="label">{t(k as "kpiSignIns")}</dt>
                  <dd className="mt-1 text-2xl font-semibold tabular-nums" data-testid={id as string}>
                    {n(v as number)}
                  </dd>
                </div>
              ))}
            </dl>
            {d.security.access_denied > 0 && (
              <p className="mt-4 flex items-center gap-2 text-sm text-warn">
                <IconAlert className="h-4 w-4" /> {t("accessDenied")}: {n(d.security.access_denied)}
              </p>
            )}
          </Card>
        )}

        {d.recent_activity && (
          <Card
            title={t("activityTitle")}
            id="recent-title"
            className="xl:col-span-2"
            action={
              <Link href="/activity" className="text-sm font-semibold text-primary hover:underline">
                {t("viewAll")}
              </Link>
            }
          >
            <ul className="divide-y divide-border text-sm" data-testid="recent-activity">
              {d.recent_activity.map((e) => (
                <li key={e.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">
                  <span className="flex items-center gap-2">
                    <span className={`h-2 w-2 rounded-full ${e.action.includes("failed") || e.action.includes("denied") || e.action.includes("locked") ? "bg-danger" : "bg-accent"}`} aria-hidden="true" />
                    <span className="font-semibold">{td(`act_${e.action}`, e.action)}</span>
                    {typeof e.details.reason === "string" && <span className="text-muted">· {td(`reason_${e.details.reason}`, e.details.reason)}</span>}
                  </span>
                  <span className="text-muted">
                    <bdi>{e.actor_type === "system" && !e.actor_label ? t("actorSystem") : e.actor_label}</bdi> · {formatRelative(lang, e.occurred_at)}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      <Card title={t("comingTitle")} id="coming-title" className="mt-6">
        <p className="-mt-2 mb-4 text-sm text-muted">{t("comingHint")}</p>
        <ul className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3" data-testid="coming-list">
          {(
            [
              ["modProposals", "10.2"],
              ["modInvoices", "10.3"],
              ["modFinance", "10.4"],
            ] as const
          ).map(([k, p]) => (
            <li key={k} className="flex items-center justify-between gap-3 rounded-md border border-dashed border-border px-3 py-2.5">
              <span>{t(k)}</span>
              <Badge>
                {t("phase")} {p}
              </Badge>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function DashboardPage() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const { state, reload } = useApi(getDashboard);
  const errorMessage = useErrorMessage();
  const name = session.status === "authenticated" ? session.me.full_name.split(" ")[0] : "";
  const now = new Date();

  return (
    <>
      <PageHeader
        title={`${t(greetingKey(now.getHours()))}${lang === "ar" ? "،" : ","} ${name}`}
        subtitle={
          <>
            {formatDate(lang, now)} · {t("dashboardSubtitle")}
          </>
        }
        action={
          <button type="button" onClick={() => void reload()} disabled={state.kind === "loading"} className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-3 text-sm font-semibold hover:bg-surface-2 disabled:opacity-50">
            <IconShield className="h-4 w-4 text-accent" />
            {t("refresh")}
          </button>
        }
      />
      {state.kind === "loading" && (
        <div className="grid gap-4" aria-busy="true" data-testid="dashboard-loading">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-28 w-full" />
            ))}
          </div>
          <Skeleton className="h-72 w-full" />
        </div>
      )}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && <DashboardBody d={state.data} />}
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <DashboardPage />
    </Guard>
  );
}
