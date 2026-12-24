"use client";

import { PrefsProvider } from "@/lib/prefs";
import { SessionProvider } from "@/lib/session";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <PrefsProvider>
      <SessionProvider>{children}</SessionProvider>
    </PrefsProvider>
  );
}
