import { Suspense } from "react";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";
import { WorkflowDetail } from "@/components/workflows/workflow-detail";

// Server component: the route param is runtime data, so it is read inside <Suspense>
// (same pattern as /agents/[key]).
export default function Page({ params }: { params: Promise<{ key: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {params.then(({ key }) => (
          <WorkflowDetail workflowKey={decodeURIComponent(key)} />
        ))}
      </Suspense>
    </Guard>
  );
}
