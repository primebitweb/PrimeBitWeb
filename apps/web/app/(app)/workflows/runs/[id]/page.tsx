import { Suspense } from "react";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";
import { RunDetail } from "@/components/workflows/run-detail";

// Server component: the route param is runtime data, so it is read inside <Suspense>.
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {params.then(({ id }) => (
          <RunDetail runId={decodeURIComponent(id)} />
        ))}
      </Suspense>
    </Guard>
  );
}
