"use client";

import { useRouter } from "next/navigation";
import { QuotationForm } from "@/components/quotations/quotation-form";
import { Card, PageHeader } from "@/components/ui";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

export function NewQuotation({ lead, client }: { lead?: string; client?: string }) {
  const { t } = usePrefs();
  const router = useRouter();
  const session = useSession();
  if (!session.can("quotations.manage")) return <p className="text-sm text-muted">{t("qNoPermission")}</p>;
  return (
    <>
      <PageHeader title={t("qNew")} subtitle={t("qNewSubtitle")} />
      <Card>
        <QuotationForm initialLead={lead} initialClient={client} onSaved={(q) => router.push(`/quotations/${q.id}`)} onCancel={() => router.back()} />
      </Card>
    </>
  );
}
