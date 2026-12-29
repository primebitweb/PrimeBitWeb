"use client";

import { useCallback, useState } from "react";
import { ServiceForm } from "@/components/services/service-form";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, PageHeader, Skeleton, inputClass, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  deleteService,
  getService,
  listServices,
  SERVICE_CATEGORIES,
  type ServiceCategory,
  type ServiceDetail,
  type ServiceItem,
  updateService,
} from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

type Show = "active" | "hidden" | "all";

function ServiceCard({ s, canManage, onEdit, onChanged, onDelete }: {
  s: ServiceItem;
  canManage: boolean;
  onEdit: () => void;
  onChanged: () => void;
  onDelete: () => void;
}) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = lang === "ar" ? s.name_ar || s.name : s.name;

  async function toggle() {
    setBusy(true);
    setError(null);
    try {
      await updateService(s.id, { active: !s.active });
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className={`grid gap-2 ${s.active ? "" : "opacity-70"}`} data-testid="service-card" data-active={s.active ? "true" : "false"}>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 font-bold">
              {name} <bdi className="font-mono text-xs font-normal text-muted">{s.code}</bdi>
            </p>
            {lang === "ar" && s.name_ar && <p className="text-xs text-muted" dir="ltr">{s.name}</p>}
          </div>
          <span className="flex flex-wrap gap-1.5">
            <Badge>{td(`svcat_${s.category}`, s.category)}</Badge>
            {!s.active && <Badge tone="warn">{t("svHidden")}</Badge>}
          </span>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1" data-testid="service-prices-view">
          {/* "starting from" reads before the price; per hour / month / year after it */}
          {s.pricing === "starting_from" && s.prices.length > 0 && <span className="text-xs text-muted">{td("svprice_starting_from", "")}</span>}
          {s.prices.length === 0 ? (
            <span className="text-sm text-muted">{t("svNoPrice")}</span>
          ) : (
            s.prices.map((p) => (
              <span key={p.currency} className="text-lg font-bold tabular-nums">
                <bdi>{formatMoney(lang, p.amount, p.currency)}</bdi>
              </span>
            ))
          )}
          {(s.pricing !== "starting_from" || s.prices.length === 0) && <span className="text-xs text-muted">{td(`svprice_${s.pricing}`, s.pricing)}</span>}
        </div>
        {s.delivery_days && <p className="text-xs text-muted">{t("svDeliveryDays", { n: s.delivery_days })}</p>}
        {canManage && (
          <div className="mt-1 flex flex-wrap gap-2">
            <Button onClick={onEdit} data-testid="service-edit">
              {t("svEditBtn")}
            </Button>
            <Button onClick={() => void toggle()} disabled={busy} data-testid="service-toggle">
              {s.active ? t("svHide") : t("svShow")}
            </Button>
            <Button variant="ghost" className="text-danger" onClick={onDelete} data-testid="service-delete">
              {t("svDeleteBtn")}
            </Button>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      </div>
    </Card>
  );
}

function ServicesPage() {
  const { t, td } = usePrefs();
  const session = useSession();
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const canManage = session.can("services.manage");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState<ServiceCategory | "">("");
  const [show, setShow] = useState<Show>("active");
  const load = useCallback(
    () => listServices({ q: q.trim() || undefined, category: category || undefined, active: show === "all" ? undefined : show === "active" }),
    [q, category, show],
  );
  const { state, reload } = useApi(load);
  const [editing, setEditing] = useState<ServiceDetail | "new" | null>(null);
  const [removing, setRemoving] = useState<ServiceItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function openEdit(s: ServiceItem) {
    setError(null);
    try {
      setEditing(await getService(s.id));
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function remove() {
    if (!removing) return;
    setBusy(true);
    try {
      await deleteService(removing.id);
      setRemoving(null);
      void reload();
    } catch (err) {
      setError(errorText(err));
      setRemoving(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title={t("svTitle")}
        subtitle={t("svSubtitle")}
        action={
          canManage && (
            <Button variant="primary" onClick={() => setEditing("new")} data-testid="service-new">
              {t("svNew")}
            </Button>
          )
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("svSearch")} aria-label={t("svSearch")}
          className={`${inputClass} !w-64`} data-testid="service-search" />
        <select value={category} onChange={(e) => setCategory(e.target.value as ServiceCategory | "")} aria-label={t("svCategory")} className={`${inputClass} !w-52`}>
          <option value="">{t("svAllCategories")}</option>
          {SERVICE_CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {td(`svcat_${c}`, c)}
            </option>
          ))}
        </select>
        <select value={show} onChange={(e) => setShow(e.target.value as Show)} aria-label={t("svShowing")} className={`${inputClass} !w-40`} data-testid="service-show">
          <option value="active">{t("svShowActive")}</option>
          <option value="hidden">{t("svShowHidden")}</option>
          <option value="all">{t("svShowAll")}</option>
        </select>
      </div>
      {error && <p role="alert" className="mb-3 text-sm text-danger">{error}</p>}
      {state.kind === "loading" && <Skeleton className="h-48 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && state.data.items.length === 0 && (
        <p className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted" data-testid="services-empty">
          {q || category || show !== "active" ? t("svNoMatch") : t("svEmpty")}
        </p>
      )}
      {state.kind === "ready" && state.data.items.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" data-testid="services-list">
          {state.data.items.map((s) => (
            <ServiceCard key={s.id} s={s} canManage={canManage} onEdit={() => void openEdit(s)} onChanged={() => void reload()} onDelete={() => setRemoving(s)} />
          ))}
        </div>
      )}
      <Dialog title={editing === "new" ? t("svNew") : t("svEdit")} open={editing !== null} onClose={() => setEditing(null)} testId="service-dialog" wide>
        {editing !== null && (
          <ServiceForm
            key={editing === "new" ? "new" : editing.id}
            service={editing === "new" ? undefined : editing}
            onSaved={() => {
              setEditing(null);
              void reload();
            }}
            onCancel={() => setEditing(null)}
          />
        )}
      </Dialog>
      <ConfirmDialog
        open={removing !== null}
        title={t("svDelete")}
        message={t("svDeleteConfirm", { name: removing?.name ?? "" })}
        confirmLabel={t("svDeleteBtn")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setRemoving(null)}
      />
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ServicesPage />
    </Guard>
  );
}
