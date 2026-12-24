"use client";

import { Guard } from "@/components/shell/app-shell";
import { BackendStatus } from "@/components/backend-status";
import { DatabaseOverview } from "@/components/database-overview";
import { PageHeader } from "@/components/ui";
import { usePrefs } from "@/lib/prefs";

function StatusPage() {
  const { t } = usePrefs();
  return (
    <>
      <PageHeader title={t("statusTitle")} subtitle={t("statusSubtitle")} />
      <div className="grid gap-6 lg:grid-cols-2">
        <BackendStatus />
        <DatabaseOverview />
      </div>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <StatusPage />
    </Guard>
  );
}
