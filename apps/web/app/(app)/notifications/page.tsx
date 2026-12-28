"use client";

import { useCallback, useEffect, useState } from "react";
import { useOpenNotification } from "@/components/notifications/bell";
import { NotificationRow } from "@/components/notifications/notification-view";
import { Guard } from "@/components/shell/app-shell";
import { Button, Card, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  markNotificationUnread,
  NOTIFICATION_CATEGORIES,
  type NotificationItem,
  type NotificationPage,
  type NotificationQuery,
  notificationsChanged,
  NOTIFICATIONS_ARRIVED_EVENT,
  NOTIFICATIONS_CHANGED_EVENT,
} from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

const PAGE_SIZE = 20;

function chip(active: boolean) {
  return `inline-flex h-9 items-center gap-2 border px-3 text-sm ${active ? "border-primary bg-primary/10 font-semibold text-primary" : "border-border bg-surface hover:bg-surface-2"}`;
}

function NotificationsPage() {
  const { t, lang } = usePrefs();
  const errorMessage = useErrorMessage();
  const openNotification = useOpenNotification();
  const [query, setQuery] = useState<NotificationQuery>({ status: "all", category: "", offset: 0 });
  const key = JSON.stringify(query);
  const load = useCallback(() => listNotifications({ ...(JSON.parse(key) as NotificationQuery), limit: PAGE_SIZE }), [key]);
  const { state, reload, setData } = useApi(load);
  const [last, setLast] = useState<NotificationPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const n = (v: number) => formatNumber(lang, v);

  // The bell (or another view) changed something: refresh quietly.
  useEffect(() => {
    const onChange = () =>
      void listNotifications({ ...(JSON.parse(key) as NotificationQuery), limit: PAGE_SIZE })
        .then(setData)
        .catch(() => undefined);
    window.addEventListener(NOTIFICATIONS_CHANGED_EVENT, onChange);
    window.addEventListener(NOTIFICATIONS_ARRIVED_EVENT, onChange);
    return () => {
      window.removeEventListener(NOTIFICATIONS_CHANGED_EVENT, onChange);
      window.removeEventListener(NOTIFICATIONS_ARRIVED_EVENT, onChange);
    };
  }, [key, setData]);

  /** Show the change at once; the server answer and the bell follow. */
  function toggle(item: NotificationItem) {
    if (!data) return;
    const read = item.read_at === null;
    const items = data.items.map((x) => (x.id === item.id ? { ...x, read_at: read ? new Date().toISOString() : null } : x));
    const delta = read ? -1 : 1;
    setData({
      ...data,
      items,
      unread: data.unread + delta,
      unread_by_category: { ...data.unread_by_category, [item.category]: data.unread_by_category[item.category] + delta },
    });
    void (read ? markNotificationRead(item.id) : markNotificationUnread(item.id)).then(notificationsChanged).catch(() => void reload());
  }

  const unreadHere = data ? (query.category ? data.unread_by_category[query.category] : data.unread) : 0;

  return (
    <>
      <PageHeader
        title={t("nfTitle")}
        subtitle={t("nfSubtitle")}
        action={
          unreadHere > 0 ? (
            <Button
              onClick={() =>
                void markAllNotificationsRead(query.category)
                  .then(notificationsChanged)
                  .catch(() => void reload())
              }
              data-testid="notifications-read-all"
            >
              {t("nfMarkAllRead")}
            </Button>
          ) : undefined
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2" role="group" aria-label={t("nfUnread")}>
        {(["all", "unread"] as const).map((s) => (
          <button key={s} type="button" aria-pressed={query.status === s} className={chip(query.status === s)} onClick={() => setQuery((q) => ({ ...q, status: s, offset: 0 }))} data-testid={`nf-status-${s}`}>
            {s === "all" ? t("nfAll") : t("nfUnread")}
            {s === "unread" && data && data.unread > 0 && <span className="rounded-full bg-primary px-1.5 text-xs font-bold text-primary-fg tabular-nums">{n(data.unread)}</span>}
          </button>
        ))}
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label={t("nfAllCategories")}>
        <button type="button" aria-pressed={!query.category} className={chip(!query.category)} onClick={() => setQuery((q) => ({ ...q, category: "", offset: 0 }))} data-testid="nf-cat-all">
          {t("nfAllCategories")}
        </button>
        {NOTIFICATION_CATEGORIES.map((c) => (
          <button key={c} type="button" aria-pressed={query.category === c} className={chip(query.category === c)} onClick={() => setQuery((q) => ({ ...q, category: c, offset: 0 }))} data-testid={`nf-cat-${c}`}>
            {t(`nfCat_${c}`)}
            {data && data.unread_by_category[c] > 0 && <span className="text-xs text-muted tabular-nums">({n(data.unread_by_category[c])})</span>}
          </button>
        ))}
      </div>

      {state.kind === "loading" && !data && <Skeleton className="h-60 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {data && (
        <Card className={`p-0 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`}>
          {data.total === 0 ? (
            <p className="p-8 text-center text-sm text-muted" data-testid="notifications-empty">
              {query.status === "unread" ? t("nfEmptyUnread") : t("nfEmpty")}
            </p>
          ) : (
            <>
              <div className="divide-y divide-border" data-testid="notifications-list">
                {data.items.map((x) => (
                  <NotificationRow key={x.id} n={x} onOpen={(item) => openNotification(item)} onToggle={toggle} />
                ))}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
                <span className="text-muted tabular-nums">{t("clShowing", { from: n(data.offset + 1), to: n(data.offset + data.items.length), total: n(data.total) })}</span>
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
      <p className="mt-4 text-xs text-muted">{t("nfInAppOnly")}</p>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <NotificationsPage />
    </Guard>
  );
}
