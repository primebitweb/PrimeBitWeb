"use client";

import Link from "next/link";
import { useCallback } from "react";
import { InvoiceStatusBadge } from "@/components/invoices/invoice-detail";
import { Card, Skeleton } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { listInvoices } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

/** Invoices of one lead or client, with what they still owe. */
export function InvoicesCard({ leadId, clientId }: { leadId?: string; clientId?: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const load = useCallback(() => listInvoices({ lead_id: leadId, client_id: clientId, limit: 20 }), [leadId, clientId]);
  const { state } = useApi(load);
  if (!session.can("invoices.read")) return null;
  const newHref = `/invoices/new?${leadId ? `lead=${leadId}` : `client=${clientId}`}`;
  return (
    <Card
      title={t("navInvoices")}
      id="invoices-title"
      action={session.can("invoices.manage") && <Link href={newHref} className="text-sm font-semibold text-primary hover:underline" data-testid="card-new-invoice">{t("iNew")}</Link>}
    >
      {state.kind === "loading" && <Skeleton className="h-12 w-full" />}
      {state.kind === "ready" && state.data.items.length === 0 && <p className="text-sm text-muted">{t("iNoneHere")}</p>}
      {state.kind === "ready" && state.data.items.length > 0 && (
        <ul className="grid gap-2 text-sm" data-testid="card-invoices">
          {state.data.items.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center justify-between gap-2">
              <Link href={`/invoices/${i.id}`} className="min-w-0 hover:underline">
                <bdi className="font-mono text-xs text-muted">{i.code}</bdi> <bdi>{i.title}</bdi>
              </Link>
              <span className="flex items-center gap-2">
                <bdi dir="ltr" className="tabular-nums">{formatMoney(lang, i.status === "issued" ? i.balance : i.total, i.currency)}</bdi>
                <InvoiceStatusBadge i={i} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
