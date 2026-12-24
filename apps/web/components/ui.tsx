"use client";

import { type ReactNode, useEffect, useRef } from "react";
import { usePrefs } from "@/lib/prefs";
import type { ApiState } from "@/hooks/use-api";
import { ApiError } from "@/lib/api";

export function Card({ title, action, children, className = "", id }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; id?: string }) {
  return (
    <section aria-labelledby={id} className={`min-w-0 border border-border bg-surface p-5 ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title && (
            <h2 id={id} className="text-base font-semibold">
              {title}
            </h2>
          )}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, action }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[28px] font-bold leading-tight tracking-tight">{title}</h1>
        <span className="rule mt-3" aria-hidden="true" />
        {subtitle && <p className="mt-3 text-sm text-muted">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

const tones = {
  neutral: "bg-surface-2 text-muted border-border",
  accent: "bg-accent-soft text-accent border-transparent",
  warn: "bg-warn-soft text-warn border-transparent",
  danger: "bg-danger-soft text-danger border-transparent",
  primary: "bg-primary/10 text-primary border-transparent",
};

export function Badge({ tone = "neutral", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-xs font-semibold ${tones[tone]}`}>{children}</span>;
}

export function Button({
  children,
  variant = "secondary",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" }) {
  const v =
    variant === "primary"
      ? "bg-primary text-primary-fg hover:bg-mint hover:text-navy"
      : variant === "ghost"
        ? "hover:bg-surface-2"
        : "border border-border bg-surface hover:bg-surface-2";
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex h-9 items-center justify-center gap-2 rounded-md px-3 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${v} ${props.className ?? ""}`}
    >
      {children}
    </button>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-surface-2 ${className}`} aria-hidden="true" />;
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = usePrefs();
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-danger-soft p-3 text-sm text-danger">
      <span>{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="font-semibold underline underline-offset-2">
          {t("retry")}
        </button>
      )}
    </div>
  );
}

/** Translate an API error into a friendly message in the current language. */
export function useErrorMessage() {
  const { t } = usePrefs();
  return (state: Extract<ApiState<unknown>, { kind: "error" }>) =>
    state.code === "database_unavailable"
      ? t("errDbDown")
      : state.status === 401
        ? t("errSessionEnded")
        : state.status === undefined
          ? t("errApiDown")
          : state.message || t("errGeneric");
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="grid gap-1.5 text-sm font-semibold">
      {label}
      {children}
      {hint && <span className="text-xs font-normal text-muted">{hint}</span>}
    </label>
  );
}

export const inputClass =
  "h-10 w-full rounded-md border border-border bg-surface px-3 text-sm font-normal outline-none focus:border-primary focus:ring-2 focus:ring-primary/20";

/** Message for an ApiError in the current language, using the API's error code when known. */
export function useApiErrorText() {
  const { t, td } = usePrefs();
  return (err: unknown): string => {
    if (!(err instanceof ApiError)) return t("errGeneric");
    if (err.status === undefined) return t("errApiDown");
    if (err.code === "database_unavailable") return t("errDbDown");
    if (err.code === "account_locked") {
      const m = Number(err.detail?.retry_after_minutes ?? 15);
      return t("err_account_locked", { m });
    }
    if (err.code) return td(`err_${err.code}`, err.message || t("errGeneric"));
    return err.message || t("errGeneric");
  };
}

/** Accessible modal: focus moves inside, Escape and the backdrop close it, focus returns afterwards. */
export function Dialog({ title, open, onClose, children, testId, wide }: { title: string; open: boolean; onClose: () => void; children: ReactNode; testId?: string; wide?: boolean }) {
  const { t } = usePrefs();
  const ref = useRef<HTMLDivElement>(null);
  // Callers pass a new onClose on every render; keep the latest in a ref so the effect below
  // runs only when the dialog opens or closes (otherwise focus would jump back to the first
  // field whenever the page behind re-renders).
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const first = ref.current?.querySelector<HTMLElement>("input, select, textarea, button:not([data-close])");
    first?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      previous?.focus?.();
    };
  }, [open]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <button type="button" aria-label={t("close")} data-close className="absolute inset-0 bg-navy/60" onClick={onClose} />
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby="dialog-title" data-testid={testId} className={`relative max-h-[90vh] w-full ${wide ? "max-w-2xl" : "max-w-lg"} overflow-y-auto border border-border bg-surface p-6`}>
        <h2 id="dialog-title" className="text-lg font-semibold">
          {title}
        </h2>
        <span className="rule mt-3" aria-hidden="true" />
        <div className="mt-5">{children}</div>
      </div>
    </div>
  );
}

/** Yes/No confirmation using Dialog. */
export function ConfirmDialog({ open, title, message, confirmLabel, danger, busy, onConfirm, onClose }: { open: boolean; title: string; message: string; confirmLabel: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void }) {
  const { t } = usePrefs();
  return (
    <Dialog title={title} open={open} onClose={onClose} testId="confirm-dialog">
      <p className="text-sm text-muted">{message}</p>
      <div className="mt-6 flex justify-end gap-2">
        <Button onClick={onClose}>{t("cancel")}</Button>
        <Button variant="primary" disabled={busy} onClick={onConfirm} className={danger ? "!bg-danger !text-white hover:!opacity-90" : ""} data-testid="confirm-ok">
          {busy ? t("saving") : confirmLabel}
        </Button>
      </div>
    </Dialog>
  );
}
