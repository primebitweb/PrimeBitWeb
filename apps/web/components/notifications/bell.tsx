"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { IconBell } from "@/components/icons";
import { NotificationRow } from "@/components/notifications/notification-view";
import {
  getUnreadNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  NOTIFICATIONS_ARRIVED_EVENT,
  NOTIFICATIONS_CHANGED_EVENT,
  type NotificationItem,
  notificationsChanged,
  type UnreadNotifications,
} from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { pushOnHere } from "@/lib/push";
import { playChime, soundOn } from "@/lib/sound";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const POLL_MS = 30_000;

/** Opening a notification: mark it read (if needed), tell the other views, go to what it is about. */
export function useOpenNotification() {
  const router = useRouter();
  return useCallback(
    (n: NotificationItem, after?: () => void) => {
      if (n.read_at === null) {
        void markNotificationRead(n.id)
          .then(notificationsChanged)
          .catch(() => undefined);
      }
      after?.();
      if (n.link) router.push(n.link);
    },
    [router],
  );
}

/** Bell in the header: unread count, refreshed every 30 seconds while the tab is visible, on focus and after changes. */
export function NotificationBell() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const allowed = session.can("notifications.read");
  const [data, setData] = useState<UnreadNotifications | null>(null);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const lastCount = useRef<number | null>(null);
  const openNotification = useOpenNotification();

  const load = useCallback(() => {
    if (!allowed || document.visibilityState === "hidden") return;
    getUnreadNotifications(8)
      .then((d) => {
        // Something arrived (or was read elsewhere): let an open notifications page refresh too.
        if (lastCount.current !== null && lastCount.current !== d.unread) window.dispatchEvent(new Event(NOTIFICATIONS_ARRIVED_EVENT));
        // A new one: a short chime, unless this device already rang with a push notification.
        if (lastCount.current !== null && d.unread > lastCount.current && soundOn() && !pushOnHere()) playChime();
        lastCount.current = d.unread;
        setData(d);
      })
      .catch(() => undefined);
  }, [allowed]);

  useEffect(() => {
    load();
    const id = window.setInterval(load, POLL_MS);
    window.addEventListener("focus", load);
    window.addEventListener(NOTIFICATIONS_CHANGED_EVENT, load);
    document.addEventListener("visibilitychange", load);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("focus", load);
      window.removeEventListener(NOTIFICATIONS_CHANGED_EVENT, load);
      document.removeEventListener("visibilitychange", load);
    };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!allowed) return null;
  const unread = data?.unread ?? 0;
  const badge = unread > 99 ? "99+" : formatNumber(lang, unread);

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => {
          setOpen((o) => !o);
          if (!open) load();
        }}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={t("nfBellLabel", { n: formatNumber(lang, unread) })}
        className="relative grid h-9 w-9 place-items-center rounded-md hover:bg-surface-2"
        data-testid="bell"
      >
        <IconBell className="h-5 w-5" />
        {unread > 0 && (
          <span className="absolute -end-0.5 -top-0.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-danger px-1 text-[10px] font-bold leading-none text-white tabular-nums" data-testid="bell-count">
            {badge}
          </span>
        )}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={t("nfTitle")}
          className="fixed inset-x-2 top-14 z-30 mt-1 overflow-hidden rounded-md border border-border bg-surface shadow-lg sm:absolute sm:inset-x-auto sm:end-0 sm:top-auto sm:w-96"
          data-testid="bell-panel"
        >
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
            <p className="text-sm font-semibold">{t("nfTitle")}</p>
            {unread > 0 && (
              <button
                type="button"
                className="text-xs font-semibold text-primary hover:underline"
                onClick={() =>
                  void markAllNotificationsRead()
                    .then(notificationsChanged)
                    .catch(() => undefined)
                }
                data-testid="bell-read-all"
              >
                {t("nfMarkAllRead")}
              </button>
            )}
          </div>
          <div className="max-h-[min(28rem,70vh)] divide-y divide-border overflow-y-auto">
            {data && data.latest.length === 0 && <p className="p-6 text-center text-sm text-muted">{t("nfEmpty")}</p>}
            {data?.latest.map((n) => (
              <NotificationRow key={n.id} n={n} compact onOpen={(x) => openNotification(x, () => setOpen(false))} />
            ))}
          </div>
          <Link href="/notifications" onClick={() => setOpen(false)} className="block border-t border-border px-4 py-2.5 text-center text-sm font-semibold text-primary hover:bg-surface-2" data-testid="bell-view-all">
            {t("nfViewAll")}
          </Link>
        </div>
      )}
    </div>
  );
}
