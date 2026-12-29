"use client";

import Link from "next/link";
import { useCallback } from "react";
import { StatusBadge } from "@/components/quotations/quotation-detail";
import { Card, Skeleton } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { listQuotations } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

/** Quotations of one lead or client, with a shortcut to write a new one for them. */
export function QuotationsCard({ leadId, clientId }: { leadId?: string; clientId?: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const load = useCallback(() => listQuotations({ lead_id: leadId, client_id: clientId, limit: 20 }), [leadId, clientId]);
  const { state } = useApi(load);
  if (!session.can("quotations.read")) return null;
  const newHref = `/quotations/new?${leadId ? `lead=${leadId}` : `client=${clientId}`}`;
  return (
    <Card
      title={t("navQuotations")}
      id="quotations-title"
      action={session.can("quotations.manage") && <Link href={newHref} className="text-sm font-semibold text-primary hover:underline" data-testid="card-new-quotation">{t("qNew")}</Link>}
    >
      {state.kind === "loading" && <Skeleton className="h-12 w-full" />}
      {state.kind === "ready" && state.data.items.length === 0 && <p className="text-sm text-muted">{t("qNoneHere")}</p>}
      {state.kind === "ready" && state.data.items.length > 0 && (
        <ul className="grid gap-2 text-sm" data-testid="card-quotations">
          {state.data.items.map((q) => (
            <li key={q.id} className="flex flex-wrap items-center justify-between gap-2">
              <Link href={`/quotations/${q.id}`} className="min-w-0 hover:underline">
                <bdi className="font-mono text-xs text-muted">{q.code}</bdi> <bdi>{q.title}</bdi>
              </Link>
              <span className="flex items-center gap-2">
                <bdi dir="ltr" className="tabular-nums">{formatMoney(lang, q.total, q.currency)}</bdi>
                <StatusBadge q={q} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
