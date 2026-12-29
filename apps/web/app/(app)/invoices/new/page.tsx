import { Suspense } from "react";
import { NewInvoice } from "@/components/invoices/new-invoice";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";

// ?lead=<id> or ?client=<id> preselects who the quotation is for (read inside <Suspense>: runtime data).
export default function Page({ searchParams }: { searchParams: Promise<{ lead?: string; client?: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {searchParams.then(({ lead, client }) => (
          <NewInvoice lead={typeof lead === "string" ? lead : undefined} client={typeof client === "string" ? client : undefined} />
        ))}
      </Suspense>
    </Guard>
  );
}
