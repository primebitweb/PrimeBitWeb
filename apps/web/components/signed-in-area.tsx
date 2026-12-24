"use client";

import { AuthBar } from "@/components/auth-bar";
import { DatabaseOverview } from "@/components/database-overview";
import { SecurityEvents } from "@/components/security-events";
import { useApi } from "@/hooks/use-api";
import { getMe } from "@/lib/api";

/** Sign-in state for the status page: who is signed in, and the cards that need a session. */
export function SignedInArea({ children }: { children: React.ReactNode }) {
  const { state, reload } = useApi(getMe);
  const me = state.kind === "ready" ? state.data : null;

  return (
    <>
      <AuthBar state={state} onSignedOut={() => void reload()} />
      <div className="mt-6 grid gap-6">
        {children}
        {me ? (
          <>
            <DatabaseOverview key={`db-${me.id}`} />
            {me.permissions.includes("audit.read") && <SecurityEvents key={`audit-${me.id}`} />}
          </>
        ) : (
          state.kind === "error" &&
          state.status === 401 && (
            <p className="rounded-xl border border-dashed border-zinc-300 p-6 text-sm text-zinc-500 dark:border-zinc-700">
              Sign in to see the database contents and security events.
            </p>
          )
        )}
      </div>
    </>
  );
}
