import { Suspense } from "react";
import { MessagePage } from "@/components/messages/messages";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";

// Server component: the route param is runtime data, so it is read inside <Suspense>.
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-60 w-full" />}>
        {params.then(({ id }) => (
          <MessagePage id={decodeURIComponent(id)} />
        ))}
      </Suspense>
    </Guard>
  );
}
