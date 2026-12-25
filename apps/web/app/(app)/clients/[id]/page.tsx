import { Suspense } from "react";
import { ClientDetail } from "@/components/clients/client-detail";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";

// Server component: the route param is runtime data, so it is read inside <Suspense>
// (same pattern as /departments/[key] and /agents/[key]).
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {params.then(({ id }) => (
          <ClientDetail clientId={decodeURIComponent(id)} />
        ))}
      </Suspense>
    </Guard>
  );
}
