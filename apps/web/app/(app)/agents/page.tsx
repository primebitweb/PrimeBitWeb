"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { AgentForm, statusTone } from "@/components/agents/agent-form";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { listAgents } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const STATUSES = ["draft", "active", "paused", "disabled"] as const;
const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";

function AgentsPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const { state, reload } = useApi(listAgents);
  const errorMessage = useErrorMessage();
  const [q, setQ] = useState("");
  const [dept, setDept] = useState("");
  const [status, setStatus] = useState("");
  const [creating, setCreating] = useState(false);
  const canManage = session.can("agents.manage");

  const departments = useMemo(() => {
    if (state.kind !== "ready") return [];
    const seen = new Map<string, { key: string; name_en: string; name_ar: string }>();
    for (const a of state.data) seen.set(a.department.key, a.department);
    return [...seen.values()];
  }, [state]);

  const rows = useMemo(() => {
    if (state.kind !== "ready") return [];
    const term = q.trim().toLowerCase();
    return state.data.filter(
      (a) =>
        (!dept || a.department.key === dept) &&
        (!status || a.status === status) &&
        (!term ||
          a.name.toLowerCase().includes(term) ||
          a.job_title.toLowerCase().includes(term) ||
          (a.name_ar ?? "").includes(q.trim()) ||
          (a.job_title_ar ?? "").includes(q.trim()) ||
          a.key.includes(term)),
    );
  }, [state, q, dept, status]);

  return (
    <>
      <PageHeader
        title={t("agTitle")}
        subtitle={t("agSubtitle")}
        action={
          canManage ? (
            <Button variant="primary" onClick={() => setCreating(true)} data-testid="agent-new">
              + {t("agNew")}
            </Button>
          ) : (
            <Badge>{t("readOnly")}</Badge>
          )
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("agSearch")}
          aria-label={t("agSearch")}
          className={`${selectClass} w-full max-w-xs`}
          data-testid="agent-search"
        />
        <select value={dept} onChange={(e) => setDept(e.target.value)} aria-label={t("agDepartment")} className={selectClass} data-testid="agent-filter-department">
          <option value="">{t("agAllDepartments")}</option>
          {departments.map((d) => (
            <option key={d.key} value={d.key}>
              {lang === "ar" ? d.name_ar : d.name_en}
            </option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={t("agStatus")} className={selectClass} data-testid="agent-filter-status">
          <option value="">{t("agAllStatuses")}</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {td(`status_${s}`, s)}
            </option>
          ))}
        </select>
      </div>

      {state.kind === "loading" && <Skeleton className="h-80 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && (
        <Card className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm" data-testid="agents-list">
              <thead>
                <tr className="label border-b border-border bg-surface-2">
                  <th className="px-4 py-2.5 text-start font-semibold">{t("colEmployee")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("agDepartment")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("colStatus")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("agModel")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id} className="border-b border-border last:border-0 hover:bg-surface-2">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <span className="grid h-9 w-9 shrink-0 place-items-center bg-navy text-xs font-bold text-mint">{a.avatar_initials}</span>
                        <div>
                          <Link href={`/agents/${a.key}`} className="font-semibold hover:text-primary hover:underline" data-testid={`agent-link-${a.key}`}>
                            {lang === "ar" ? a.name_ar ?? a.name : a.name}
                          </Link>
                          <p className="text-xs text-muted">{lang === "ar" ? a.job_title_ar ?? a.job_title : a.job_title}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Link href={`/departments/${a.department.key}`} className="hover:text-primary hover:underline">
                        {lang === "ar" ? a.department.name_ar : a.department.name_en}
                      </Link>
                      {a.is_department_head && (
                        <span className="ms-2">
                          <Badge tone="primary">{t("agHead")}</Badge>
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={statusTone(a.status)}>{td(`status_${a.status}`, a.status)}</Badge>
                    </td>
                    <td className="px-4 py-3 text-muted">{a.model_configured ? t("modelConnected") : t("modelNotConnected")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && <p className="p-6 text-center text-sm text-muted">{t("agNoResults")}</p>}
        </Card>
      )}

      <Dialog title={t("agNew")} open={creating} onClose={() => setCreating(false)} testId="agent-dialog" wide>
        <AgentForm
          defaultDepartment={dept || undefined}
          onCancel={() => setCreating(false)}
          onSaved={(a) => {
            setCreating(false);
            router.push(`/agents/${a.key}`);
          }}
        />
      </Dialog>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <AgentsPage />
    </Guard>
  );
}
