"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { DepartmentForm } from "@/components/departments/department-form";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { listDepartments } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

function DepartmentsPage() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const { state, reload } = useApi(listDepartments);
  const errorMessage = useErrorMessage();
  const [q, setQ] = useState("");
  const [showInactive, setShowInactive] = useState(true);
  const [creating, setCreating] = useState(false);
  const canManage = session.can("departments.manage");

  const rows = useMemo(() => {
    if (state.kind !== "ready") return [];
    const term = q.trim().toLowerCase();
    return state.data.filter(
      (d) =>
        (showInactive || d.is_active) &&
        (!term || d.name_en.toLowerCase().includes(term) || d.name_ar.includes(q.trim()) || d.key.includes(term)),
    );
  }, [state, q, showInactive]);

  return (
    <>
      <PageHeader
        title={t("deptTitle")}
        subtitle={t("deptSubtitle")}
        action={
          canManage ? (
            <Button variant="primary" onClick={() => setCreating(true)} data-testid="department-new">
              + {t("deptNew")}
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
          placeholder={t("deptSearch")}
          aria-label={t("deptSearch")}
          className="h-10 w-full max-w-xs border border-border bg-surface px-3 text-sm outline-none focus:border-primary"
          data-testid="department-search"
        />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} className="h-4 w-4 accent-[#1d56f8]" />
          {t("deptShowInactive")}
        </label>
      </div>

      {state.kind === "loading" && <Skeleton className="h-80 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && (
        <Card className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm" data-testid="departments-table">
              <thead>
                <tr className="label border-b border-border bg-surface-2">
                  <th className="px-4 py-2.5 text-start font-semibold">{t("navDepartments")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("deptManager")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("deptHeadAgent")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("deptEmployees")}</th>
                  <th className="px-4 py-2.5 text-start font-semibold">{t("colStatus")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <tr key={d.id} className="border-b border-border last:border-0 hover:bg-surface-2">
                    <td className="px-4 py-3">
                      <Link href={`/departments/${d.key}`} className="font-semibold hover:text-primary hover:underline" data-testid={`dept-link-${d.key}`}>
                        {lang === "ar" ? d.name_ar : d.name_en}
                      </Link>
                      <p className="text-xs text-muted">{lang === "ar" ? d.name_en : d.name_ar}</p>
                    </td>
                    <td className="px-4 py-3">{d.manager ? d.manager.full_name : <span className="text-muted">—</span>}</td>
                    <td className="px-4 py-3">
                      {d.head_agent ? (lang === "ar" ? d.head_agent.name_ar ?? d.head_agent.name : d.head_agent.name) : <span className="text-muted">—</span>}
                    </td>
                    <td className="px-4 py-3 tabular-nums">{formatNumber(lang, d.agent_count)}</td>
                    <td className="px-4 py-3">
                      <Badge tone={d.is_active ? "accent" : "neutral"}>{d.is_active ? t("deptActive") : t("deptInactive")}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && <p className="p-6 text-center text-sm text-muted">{t("deptNoResults")}</p>}
        </Card>
      )}

      <Dialog title={t("deptNew")} open={creating} onClose={() => setCreating(false)} testId="department-dialog">
        <DepartmentForm
          onCancel={() => setCreating(false)}
          onSaved={(d) => {
            setCreating(false);
            router.push(`/departments/${d.key}`);
          }}
        />
      </Dialog>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <DepartmentsPage />
    </Guard>
  );
}
