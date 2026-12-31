import { CampaignsPage } from "@/components/leads/campaigns";
import { Guard } from "@/components/shell/app-shell";

export default function Page() {
  return (
    <Guard>
      <CampaignsPage />
    </Guard>
  );
}
