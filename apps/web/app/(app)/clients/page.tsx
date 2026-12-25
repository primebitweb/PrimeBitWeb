"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ClientForm, clientStatusTone } from "@/components/clients/client-form";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { CLIENT_SOURCES, CLIENT_STATUSES, type ClientPage, type ClientQuery, listClients, listUsers, type UserItem } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { formatPhone } from "@/lib/phone";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const PAGE_SIZE = 25;
const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";

function ClientsPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const canManage = session.can("clients.manage");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState<ClientQuery>({ sort: "name", offset: 0 });
  const [users, setUsers] = useState<UserItem[]>([]);
  const [creating, setCreating] = useState(false);

  // Search runs on the server (clients are paged): wait for a short pause in typing.
  useEffect(() => {
    const id = setTimeout(() => setQuery((q) => (q.q === search.trim() ? q : { ...q, q: search.trim(), offset: 0 })), 300);
    return () => clearTimeout(id);
  }, [search]);

  useEffect(() => {
    if (session.can("users.read")) listUsers().then(setUsers).catch(() => setUsers([]));
  }, [session]);

  const load = useCallback(() => listClients({ ...query, limit: PAGE_SIZE }), [query]);
  const { state, reload } = useApi(load);
  // While the next page or filter loads, keep showing the previous results (dimmed) instead of a skeleton.
  const [last, setLast] = useState<ClientPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const set = (k: keyof ClientQuery) => (e: { target: { value: string } }) => setQuery((q) => ({ ...q, [k]: e.target.value, offset: 0 }));
  const n = (v: number) => formatNumber(lang, v);
  const filtered = Boolean(query.q || query.status || query.source || query.owner);

  return (
    <>
      <PageHeader
        title={t("clTitle")}
        subtitle={t("clSubtitle")}
        action={
          canManage ? (
            <Button variant="primary" onClick={() => setCreating(true)} data-testid="client-new">
              + {t("clNew")}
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
          placeholder={t("clSearch")}
          aria-label={t("clSearch")}
          className={`${selectClass} w-full max-w-sm`}
          data-testid="client-search"
        />
        <select value={query.status ?? ""} onChange={set("status")} aria-label={t("clStatus")} className={selectClass} data-testid="client-filter-status">
          <option value="">{t("clAllStatuses")}</option>
          {CLIENT_STATUSES.map((s) => (
            <option key={s} value={s}>
              {td(`cstatus_${s}`, s)}
            </option>
          ))}
        </select>
        <select value={query.source ?? ""} onChange={set("source")} aria-label={t("clSource")} className={selectClass} data-testid="client-filter-source">
          <option value="">{t("clAllSources")}</option>
          {CLIENT_SOURCES.map((s) => (
            <option key={s} value={s}>
              {td(`csource_${s}`, s)}
            </option>
          ))}
        </select>
        {users.length > 0 && (
          <select value={query.owner ?? ""} onChange={set("owner")} aria-label={t("clOwner")} className={selectClass} data-testid="client-filter-owner">
            <option value="">{t("clAllOwners")}</option>
            <option value="none">{t("clNoOwner")}</option>
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
              </option>
            ))}
          </select>
        )}
        <select value={query.sort} onChange={set("sort")} aria-label="sort" className={selectClass} data-testid="client-sort">
          <option value="name">{t("clSortName")}</option>
          <option value="recent">{t("clSortRecent")}</option>
        </select>
      </div>

      {state.kind === "loading" && !data && <Skeleton className="h-80 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {data && (
        <Card className={`p-0 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`}>
          {data.total === 0 ? (
            <div className="p-8 text-center text-sm text-muted" data-testid="clients-empty">
              <p>{filtered ? t("clNoResults") : t("clEmpty")}</p>
              {!filtered && canManage && (
                <Button variant="primary" className="mt-4" onClick={() => setCreating(true)}>
                  + {t("clNew")}
                </Button>
              )}
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm" data-testid="clients-list">
                  <thead>
                    <tr className="label border-b border-border bg-surface-2">
                      <th className="px-4 py-2.5 text-start font-semibold">{t("clColClient")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("clColContact")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("clColLocation")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("clColOwner")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("clStatus")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((c) => (
                      <tr key={c.id} className="border-b border-border last:border-0 hover:bg-surface-2">
                        <td className="px-4 py-3">
                          <Link href={`/clients/${c.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline" data-testid="client-link">
                            {c.name}
                          </Link>
                          <p className="text-xs text-muted">{td(`csource_${c.source}`, c.source)}</p>
                        </td>
                        <td className="px-4 py-3">
                          {c.contact_name && <p dir="auto">{c.contact_name}</p>}
                          <p className="text-xs text-muted">
                            {c.email || c.phone ? <bdi dir="ltr">{[c.email, c.phone && formatPhone(c.phone)].filter(Boolean).join(" · ")}</bdi> : "—"}
                          </p>
                        </td>
                        <td className="px-4 py-3" dir="auto">
                          {[c.city, c.country].filter(Boolean).join("، ") || <span className="text-muted">—</span>}
                        </td>
                        <td className="px-4 py-3">{c.owner?.full_name ?? <span className="text-muted">—</span>}</td>
                        <td className="px-4 py-3">
                          <Badge tone={clientStatusTone(c.status)}>{td(`cstatus_${c.status}`, c.status)}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
                <span className="text-muted tabular-nums" data-testid="clients-range">
                  {t("clShowing", {
                    from: n(data.offset + 1),
                    to: n(data.offset + data.items.length),
                    total: n(data.total),
                  })}
                </span>
                <div className="flex gap-2">
                  <Button disabled={data.offset === 0} onClick={() => setQuery((q) => ({ ...q, offset: Math.max(0, (q.offset ?? 0) - PAGE_SIZE) }))} data-testid="clients-prev">
                    {t("clPrev")}
                  </Button>
                  <Button
                    disabled={data.offset + data.items.length >= data.total}
                    onClick={() => setQuery((q) => ({ ...q, offset: (q.offset ?? 0) + PAGE_SIZE }))}
                    data-testid="clients-next"
                  >
                    {t("clNext")}
                  </Button>
                </div>
              </div>
            </>
          )}
        </Card>
      )}

      <Dialog title={t("clNew")} open={creating} onClose={() => setCreating(false)} testId="client-dialog" wide>
        <ClientForm
          onCancel={() => setCreating(false)}
          onSaved={(c) => {
            setCreating(false);
            router.push(`/clients/${c.id}`);
          }}
        />
      </Dialog>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ClientsPage />
    </Guard>
  );
}
