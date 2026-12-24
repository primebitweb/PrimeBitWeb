"use client";

import Link from "next/link";
import { useState } from "react";
import type { ApiState } from "@/hooks/use-api";
import { logout, type Me } from "@/lib/api";

export function AuthBar({ state, onSignedOut }: { state: ApiState<Me>; onSignedOut: () => void }) {
  const [busy, setBusy] = useState(false);

  async function signOut() {
    setBusy(true);
    try {
      await logout();
    } finally {
      setBusy(false);
      onSignedOut();
    }
  }

  return (
    <div className="flex min-h-10 items-center justify-end gap-3 text-sm" data-testid="auth-bar">
      {state.kind === "loading" && <span className="text-zinc-500">Checking sign-in…</span>}
      {state.kind === "error" && state.status === 401 && (
        <Link href="/login" className="rounded-md bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700">
          Sign in
        </Link>
      )}
      {state.kind === "error" && state.status !== 401 && <span className="text-amber-700 dark:text-amber-400">{state.message}</span>}
      {state.kind === "ready" && (
        <>
          <span>
            Signed in as <strong data-testid="me-name">{state.data.full_name}</strong>{" "}
            <span className="rounded bg-zinc-200 px-1.5 py-0.5 text-xs font-semibold uppercase dark:bg-zinc-800">
              {state.data.roles.join(", ") || "no role"}
            </span>
          </span>
          <button
            type="button"
            onClick={() => void signOut()}
            disabled={busy}
            className="rounded-md border border-zinc-300 px-3 py-1.5 font-medium hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
          >
            Sign out
          </button>
        </>
      )}
    </div>
  );
}
