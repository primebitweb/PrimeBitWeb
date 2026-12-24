import { Suspense } from "react";
import { DepartmentDetail } from "@/components/departments/department-detail";
import { Guard } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui";

// Server component: with Cache Components the route param is runtime data, so it is
// read inside <Suspense> (see node_modules/next/dist/docs/.../dynamic-routes.md).
export default function Page({ params }: { params: Promise<{ key: string }> }) {
  return (
    <Guard>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        {params.then(({ key }) => (
          <DepartmentDetail deptKey={decodeURIComponent(key)} />
        ))}
      </Suspense>
    </Guard>
  );
}
