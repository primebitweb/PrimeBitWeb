import type { ReactNode } from "react";
import { AppShell } from "@/components/shell/app-shell";

/** Every page in this group needs a signed-in user (AppShell redirects to /login). */
export default function AppLayout({ children }: Readonly<{ children: ReactNode }>) {
  return <AppShell>{children}</AppShell>;
}
