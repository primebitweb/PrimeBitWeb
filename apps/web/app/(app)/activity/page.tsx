"use client";

import { Guard } from "@/components/shell/app-shell";
import { useCallback, useEffect, useState } from "react";
import { Card, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { ApiError, type AuditEntry, getAuditPage } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const FILTERS = [
  { key: "filterAll", action: undefined },
  { key: "filterAuth", action: "auth." },
  { key: "filterUser", action: "user." },
  { key: "filterSystem", action: "database." },
  { key: "filterAI", action: "ai." },
  { key: "filterWorkflows", action: "workflow." },
  { key: "filterServices", action: "service." },
  { key: "filterQuotations", action: "quotation." },
  { key: "filterInvoices", action: "invoice." },
  { key: "filterPayments", action: "payment." },
] as const;

function ActivityPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [filter, setFilter] = useState(0);
  const [items, setItems] = useState<AuditEntry[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (reset: boolean, from: string | null) => {
      setLoading(true);
      setError(null);
      try {
        const page = await getAuditPage(reset ? null : from, FILTERS[filter].action);
        setItems((prev) => (reset ? page.items : [...prev, ...page.items]));
        setCursor(page.next_cursor);
      } catch (err) {
        setError(err instanceof ApiError && err.code === "database_unavailable" ? t("errDbDown") : err instanceof ApiError && err.status === undefined ? t("errApiDown") : t("errGeneric"));
      } finally {
        setLoading(false);
      }
    },
    [filter, t],
  );

  useEffect(() => {
    // (Re)load the first page whenever the filter changes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (session.can("audit.read")) void load(true, null);
  }, [load, session]);

  if (!session.can("audit.read")) {
    return (
      <>
        <PageHeader title={t("activityPageTitle")} />
        <p role="alert" className="rounded-md bg-warn-soft p-4 text-sm text-warn">
          {t("noPermissionAudit")}
        </p>
      </>
    );
  }

  return (
    <>
      <PageHeader title={t("activityPageTitle")} subtitle={t("activityPageSubtitle")} />
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label={t("colAction")}>
        {FILTERS.map((f, i) => (
          <button
            key={f.key}
            type="button"
            aria-pressed={filter === i}
            onClick={() => setFilter(i)}
            className={`h-8 rounded-md border px-3 text-sm font-semibold ${filter === i ? "border-primary bg-primary text-primary-fg" : "border-border bg-surface hover:bg-surface-2"}`}
          >
            {t(f.key)}
          </button>
        ))}
      </div>
      <Card className="p-0">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm" data-testid="audit-table">
            <thead>
              <tr className="label border-b border-border bg-surface-2">
                <th className="px-4 py-2.5 text-start font-semibold">{t("colWhen")}</th>
                <th className="px-4 py-2.5 text-start font-semibold">{t("colAction")}</th>
                <th className="px-4 py-2.5 text-start font-semibold">{t("colActor")}</th>
                <th className="px-4 py-2.5 text-start font-semibold">{t("colIp")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((e) => {
                const bad = e.action.includes("failed") || e.action.includes("denied") || e.action.includes("locked");
                return (
                  <tr key={e.id} className="border-b border-border last:border-0">
                    <td className="whitespace-nowrap px-4 py-2.5 text-muted tabular-nums">{formatDateTime(lang, e.occurred_at)}</td>
                    <td className="px-4 py-2.5">
                      <span className={`font-semibold ${bad ? "text-danger" : ""}`}>{td(`act_${e.action}`, e.action)}</span>
                      {typeof e.details.reason === "string" && <span className="text-muted"> · {td(`reason_${e.details.reason}`, e.details.reason)}</span>}
                      {typeof e.details.permission === "string" && <span className="text-muted"> · {e.details.permission}</span>}
                    </td>
                    <td className="px-4 py-2.5">{e.actor_type === "system" && !e.actor_label ? t("actorSystem") : e.actor_label}</td>
                    <td className="px-4 py-2.5 text-muted" dir="ltr">
                      {e.ip_address ?? "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {loading && (
          <div className="grid gap-2 p-4" aria-busy="true">
            <Skeleton />
            <Skeleton className="h-4 w-2/3" />
          </div>
        )}
        {error && (
          <div className="p-4">
            <ErrorBox message={error} onRetry={() => void load(items.length === 0, cursor)} />
          </div>
        )}
        {!loading && !error && (
          <div className="flex justify-center border-t border-border p-3">
            {cursor ? (
              <button type="button" onClick={() => void load(false, cursor)} className="h-9 rounded-md px-4 text-sm font-semibold text-primary hover:bg-surface-2" data-testid="load-more">
                {t("loadMore")}
              </button>
            ) : (
              <span className="text-sm text-muted">{items.length ? t("endOfLog") : t("noData")}</span>
            )}
          </div>
        )}
      </Card>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ActivityPage />
    </Guard>
  );
}
