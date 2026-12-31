import { LeadReportPage } from "@/components/leads/lead-report";
import { Guard } from "@/components/shell/app-shell";

export default function Page() {
  return (
    <Guard>
      <LeadReportPage />
    </Guard>
  );
}
