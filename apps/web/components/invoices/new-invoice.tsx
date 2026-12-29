"use client";

import { useRouter } from "next/navigation";
import { QuotationForm } from "@/components/quotations/quotation-form";
import { Card, PageHeader } from "@/components/ui";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

export function NewInvoice({ lead, client }: { lead?: string; client?: string }) {
  const { t } = usePrefs();
  const router = useRouter();
  const session = useSession();
  if (!session.can("invoices.manage")) return <p className="text-sm text-muted">{t("iNoPermission")}</p>;
  return (
    <>
      <PageHeader title={t("iNew")} subtitle={t("iNewSubtitle")} />
      <Card>
        <QuotationForm kind="invoice" initialLead={lead} initialClient={client} onSaved={(i) => router.push(`/invoices/${i.id}`)} onCancel={() => router.back()} />
      </Card>
    </>
  );
}
