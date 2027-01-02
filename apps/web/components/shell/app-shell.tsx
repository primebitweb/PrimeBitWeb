"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  IconActivity, IconBot, IconFileText, IconGlobe, IconInbox, IconMail,
  IconReceipt,
  IconChart,
  IconChevron,
  IconPackage, IconWorkflow, IconBriefcase, IconBuilding, IconChecklist, IconShieldCheck, IconSparkle, IconFolder, IconTarget, IconClose, IconDashboard, IconLogout, IconMenu, IconMoon, IconSettings, IconStatus, IconSun, IconUser,
} from "@/components/icons";
import { Skeleton } from "@/components/ui";
import type { MessageKey } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";
import { notificationsChanged } from "@/lib/api";
import { registerServiceWorker } from "@/lib/push";
import { unlockSound } from "@/lib/sound";
import { EmergencyBanner } from "@/components/approvals/emergency";
import { NotificationBell } from "@/components/notifications/bell";

type NavItem = { href: string; label: MessageKey; icon: (p: { className?: string }) => React.ReactNode; permission?: string };

const DASHBOARD: NavItem = { href: "/", label: "navDashboard", icon: IconDashboard };

/** The sidebar in groups that open and close, so every page stays reachable on any screen height. */
type NavGroup = { key: string; label: MessageKey; items: NavItem[] };
const NAV_GROUPS: NavGroup[] = [
  {
    key: "sales",
    label: "navGroupSales",
    items: [
      { href: "/leads", label: "navLeads", icon: IconTarget, permission: "leads.read" },
      { href: "/leads/campaigns", label: "navLeadCampaigns", icon: IconGlobe, permission: "leads.read" },
      { href: "/leads/reports", label: "navLeadReports", icon: IconChart, permission: "leads.read" },
      { href: "/clients", label: "navClients", icon: IconBriefcase, permission: "clients.read" },
    ],
  },
  {
    key: "finance",
    label: "navGroupFinance",
    items: [
      { href: "/services", label: "navServices", icon: IconPackage, permission: "services.read" },
      { href: "/quotations", label: "navQuotations", icon: IconFileText, permission: "quotations.read" },
      { href: "/invoices", label: "navInvoices", icon: IconReceipt, permission: "invoices.read" },
      { href: "/reports", label: "navReports", icon: IconChart, permission: "finance.reports" },
    ],
  },
  {
    key: "work",
    label: "navGroupWork",
    items: [
      { href: "/projects", label: "navProjects", icon: IconFolder, permission: "projects.read" },
      { href: "/tasks", label: "navTasks", icon: IconChecklist, permission: "tasks.read" },
    ],
  },
  {
    key: "ai",
    label: "navGroupAI",
    items: [
      { href: "/agents", label: "navAgents", icon: IconBot, permission: "agents.read" },
      { href: "/workflows", label: "navWorkflows", icon: IconWorkflow, permission: "workflows.read" },
      { href: "/approvals", label: "navApprovals", icon: IconShieldCheck, permission: "approvals.read" },
      { href: "/messages", label: "navMessages", icon: IconMail, permission: "approvals.read" },
      { href: "/inbox", label: "navInbox", icon: IconInbox, permission: "approvals.read" },
      { href: "/ai", label: "navAI", icon: IconSparkle, permission: "ai.read" },
    ],
  },
  {
    key: "company",
    label: "navGroupCompany",
    items: [
      { href: "/departments", label: "navDepartments", icon: IconBuilding, permission: "departments.read" },
      { href: "/activity", label: "navActivity", icon: IconActivity, permission: "audit.read" },
      { href: "/status", label: "navStatus", icon: IconStatus },
    ],
  },
];
const NAV_BOTTOM: NavItem[] = [
  { href: "/profile", label: "navProfile", icon: IconUser },
  { href: "/settings", label: "navSettings", icon: IconSettings },
];

export function initials(name: string) {
  return name.trim().split(/\s+/).slice(0, 2).map((p) => p[0]?.toUpperCase() ?? "").join("");
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = usePrefs();
  const session = useSession();
  const path = usePathname();
  // A group is open when you opened it, or (until you choose) when it holds the page you are on.
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  // the most specific item wins (/leads/campaigns, not /leads, on a campaign's page)
  const hrefs = NAV_GROUPS.flatMap((g) => g.items.map((i) => i.href));
  const isActive = (href: string) =>
    href === "/" ? path === "/" : path.startsWith(href) && !hrefs.some((h) => h.length > href.length && h.startsWith(href) && path.startsWith(h));
  const link = (item: NavItem, nested = false) => {
    if (item.permission && !session.can(item.permission)) return null;
    const active = isActive(item.href);
    const Icon = item.icon;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        className={`relative flex h-9 shrink-0 items-center gap-3 rounded-md px-3 text-sm font-semibold transition ${nested ? "ps-5" : ""} ${
          active ? "bg-sidebar-active text-white" : "text-sidebar-fg hover:bg-white/5 hover:text-white"
        }`}
      >
        {active && <span className="absolute inset-y-2 start-0 w-0.5 rounded bg-mint" aria-hidden="true" />}
        <Icon className="h-[18px] w-[18px] shrink-0" />
        {t(item.label)}
      </Link>
    );
  };
  return (
    <div className="flex h-full flex-col bg-sidebar px-3 py-4">
      <Link href="/" onClick={onNavigate} className="mb-5 flex shrink-0 items-center gap-2 px-2" aria-label="PrimeBitWeb">
        <Image src="/logo-on-dark.svg" alt="PrimeBitWeb" width={1527} height={175} unoptimized className="h-5 w-auto" priority />
      </Link>
      <p className="mb-2 shrink-0 px-3 text-[11px] font-semibold uppercase tracking-widest text-sidebar-fg/60">{t("appTagline")}</p>
      <nav aria-label={t("navMain")} className="-mx-1 flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-1 pb-2 [scrollbar-width:thin]" data-testid="sidebar-nav">
        {link(DASHBOARD)}
        {NAV_GROUPS.map((g) => {
          const items = g.items.filter((i) => !i.permission || session.can(i.permission));
          if (items.length === 0) return null;
          const holdsPage = items.some((i) => isActive(i.href));
          const open = chosen[g.key] ?? holdsPage;
          const panel = `nav-group-${g.key}`;
          return (
            <div key={g.key} className="grid gap-0.5" data-testid="nav-group" data-group={g.key}>
              <button
                type="button"
                onClick={() => setChosen((c) => ({ ...c, [g.key]: !open }))}
                aria-expanded={open}
                aria-controls={panel}
                className={`mt-1 flex h-8 items-center justify-between rounded-md px-3 text-xs font-bold uppercase tracking-wide transition hover:bg-white/5 ${
                  holdsPage && !open ? "text-white" : "text-sidebar-fg/80"
                }`}
                data-testid={`nav-group-${g.key}`}
              >
                <span>{t(g.label)}</span>
                <IconChevron className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-90" : "rtl:rotate-180"}`} />
              </button>
              {open && (
                <div id={panel} className="grid gap-0.5">
                  {items.map((i) => link(i, true))}
                </div>
              )}
            </div>
          );
        })}
      </nav>
      <div className="grid shrink-0 gap-1 border-t border-white/10 pt-3" data-testid="sidebar-bottom">{NAV_BOTTOM.map((i) => link(i))}</div>
    </div>
  );
}

function UserMenu() {
  const { t, td } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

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

  if (session.status !== "authenticated") return null;
  const me = session.me;
  const role = me.roles[0];

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={t("userMenu")}
        className="flex items-center gap-2 rounded-md p-1 pe-2 hover:bg-surface-2"
        data-testid="user-menu"
      >
        <span className="grid h-8 w-8 place-items-center rounded-full bg-primary text-xs font-bold text-primary-fg">{initials(me.full_name)}</span>
        <span className="hidden text-start leading-tight sm:block">
          <span className="block text-sm font-semibold" data-testid="me-name">{me.full_name}</span>
          <span className="block text-xs text-muted">{role ? td(`roles_${role}`, role) : ""}</span>
        </span>
      </button>
      {open && (
        <div role="menu" className="absolute end-0 z-30 mt-2 w-56 rounded-md border border-border bg-surface p-1 shadow-lg">
          <div className="border-b border-border px-3 py-2 text-xs text-muted">{me.email}</div>
          <Link role="menuitem" href="/profile" onClick={() => setOpen(false)} className="flex h-9 items-center gap-2 rounded px-3 text-sm hover:bg-surface-2">
            <IconUser className="h-4 w-4" /> {t("navProfile")}
          </Link>
          <Link role="menuitem" href="/settings" onClick={() => setOpen(false)} className="flex h-9 items-center gap-2 rounded px-3 text-sm hover:bg-surface-2">
            <IconSettings className="h-4 w-4" /> {t("navSettings")}
          </Link>
          <button
            role="menuitem"
            type="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              await session.signOut();
              router.replace("/login");
            }}
            className="flex h-9 w-full items-center gap-2 rounded px-3 text-sm text-danger hover:bg-danger-soft"
          >
            <IconLogout className="h-4 w-4" /> {busy ? t("signingOut") : t("signOut")}
          </button>
        </div>
      )}
    </div>
  );
}

export function LanguageToggle() {
  const { t, lang, setLang } = usePrefs();
  return (
    <button
      type="button"
      onClick={() => setLang(lang === "ar" ? "en" : "ar")}
      className="h-9 min-w-9 rounded-md px-2 text-sm font-semibold hover:bg-surface-2"
      aria-label={t("langLabel")}
      data-testid="lang-toggle"
      lang={lang === "ar" ? "en" : "ar"}
    >
      {t("switchLang")}
    </button>
  );
}

export function ThemeToggle() {
  const { t, setTheme } = usePrefs();
  const toggle = () => setTheme(document.documentElement.classList.contains("dark") ? "light" : "dark");
  return (
    <button type="button" onClick={toggle} className="grid h-9 w-9 place-items-center rounded-md hover:bg-surface-2" aria-label={t("toggleTheme")} data-testid="theme-toggle">
      <IconMoon className="h-[18px] w-[18px] dark:hidden" />
      <IconSun className="hidden h-[18px] w-[18px] dark:block" />
    </button>
  );
}

/**
 * Navigation chrome for signed-in pages. It always renders {children} (Next.js 16 validates
 * every segment); each page wraps its content in <Guard>, which handles loading, errors and
 * the redirect to /login.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { t } = usePrefs();
  const session = useSession();
  const [drawer, setDrawer] = useState(false);
  const signedIn = session.status === "authenticated";

  // Phase 11b: the service worker that shows push notifications, and the in-app chime (allowed after a first tap).
  useEffect(() => {
    if (!signedIn) return;
    registerServiceWorker();
    const onMessage = (e: MessageEvent) => {
      if (e.data?.type === "pbw-push") notificationsChanged();
    };
    navigator.serviceWorker?.addEventListener("message", onMessage);
    window.addEventListener("pointerdown", unlockSound, { once: true });
    window.addEventListener("keydown", unlockSound, { once: true });
    return () => {
      navigator.serviceWorker?.removeEventListener("message", onMessage);
      window.removeEventListener("pointerdown", unlockSound);
      window.removeEventListener("keydown", unlockSound);
    };
  }, [signedIn]);

  if (session.status !== "authenticated") return <>{children}</>;

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="hidden bg-sidebar lg:block">
        <div className="sticky top-0 h-screen">
        <Sidebar />
        </div>
      </aside>

      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label={t("navMain")}>
          <button type="button" className="absolute inset-0 bg-black/50" onClick={() => setDrawer(false)} aria-label={t("closeMenu")} />
          <div className="absolute inset-y-0 start-0 w-64">
            <Sidebar onNavigate={() => setDrawer(false)} />
            <button type="button" onClick={() => setDrawer(false)} className="absolute end-2 top-3 grid h-9 w-9 place-items-center rounded-md text-white hover:bg-white/10" aria-label={t("closeMenu")}>
              <IconClose />
            </button>
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-border bg-surface/90 px-4 backdrop-blur lg:px-6">
          <button type="button" className="grid h-9 w-9 place-items-center rounded-md hover:bg-surface-2 lg:hidden" onClick={() => setDrawer(true)} aria-label={t("openMenu")} data-testid="open-menu">
            <IconMenu />
          </button>
          <Image src="/logo-on-light.svg" alt="PrimeBitWeb" width={1527} height={175} unoptimized className="h-4 w-auto lg:hidden dark:hidden" />
          <Image src="/logo-on-dark.svg" alt="" width={1527} height={175} unoptimized className="hidden h-4 w-auto dark:block dark:lg:hidden" />
          <div className="ms-auto flex items-center gap-1">
            <NotificationBell />
            <LanguageToggle />
            <ThemeToggle />
            <span className="mx-1 h-6 w-px bg-border" aria-hidden="true" />
            <UserMenu />
          </div>
        </header>
        <EmergencyBanner />
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 lg:px-8 lg:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}


/** Renders the page only for a signed-in user; otherwise loading, error, or redirect to /login. */
export function Guard({ children }: { children: React.ReactNode }) {
  const { t } = usePrefs();
  const session = useSession();
  const router = useRouter();

  // The current path is read in the browser only when redirecting, so Guard uses no
  // URL hooks and pages with dynamic segments can still be prerendered (Next.js 16).
  useEffect(() => {
    if (session.status !== "anonymous") return;
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    router.replace(`/login?next=${next}${session.ended ? "&ended=1" : ""}`);
  }, [session, router]);

  if (session.status === "authenticated") return <>{children}</>;

  if (session.status === "error") {
    return (
      <div className="grid min-h-screen place-items-center p-6">
        <div role="alert" className="max-w-md border border-border bg-surface p-6 text-center">
          <span className="rule mx-auto mb-4" aria-hidden="true" />
          <p className="font-semibold">{session.error.code === "database_unavailable" ? t("errDbDown") : t("errApiDown")}</p>
          <button type="button" onClick={() => void session.refresh()} className="mt-4 h-10 bg-primary px-4 text-sm font-semibold text-primary-fg hover:bg-mint hover:text-navy">
            {t("retry")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="grid min-h-screen place-items-center" aria-busy="true">
      <div className="w-64 space-y-3">
        <Skeleton className="h-5 w-32" />
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-3/4" />
        <span className="sr-only">{t("loading")}</span>
      </div>
    </div>
  );
}
