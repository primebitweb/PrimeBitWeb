import { Suspense } from "react";
import { CampaignDetail } from "@/components/leads/campaigns";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";

// Server component: the route param is runtime data, so it is read inside <Suspense>.
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {params.then(({ id }) => (
          <CampaignDetail id={decodeURIComponent(id)} />
        ))}
      </Suspense>
    </Guard>
  );
}
