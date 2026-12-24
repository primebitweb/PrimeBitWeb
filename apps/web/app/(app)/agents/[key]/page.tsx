import { Suspense } from "react";
import { AgentDetail } from "@/components/agents/agent-detail";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";

// Server component: the route param is runtime data, so it is read inside <Suspense>
// (same pattern as /departments/[key]).
export default function Page({ params }: { params: Promise<{ key: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {params.then(({ key }) => (
          <AgentDetail agentKey={decodeURIComponent(key)} />
        ))}
      </Suspense>
    </Guard>
  );
}
