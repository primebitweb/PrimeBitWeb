"use client";

import { useCallback, useEffect, useState } from "react";

export type ApiState<T> =
  | { kind: "loading" }
  | { kind: "ready"; data: T; latencyMs: number; checkedAt: Date }
  | { kind: "error"; message: string; checkedAt: Date };

/** Load an API resource on mount, with a reload function. */
export function useApi<T>(load: () => Promise<T>) {
  const [state, setState] = useState<ApiState<T>>({ kind: "loading" });

  const reload = useCallback(async () => {
    setState({ kind: "loading" });
    const started = performance.now();
    try {
      const data = await load();
      setState({ kind: "ready", data, latencyMs: Math.round(performance.now() - started), checkedAt: new Date() });
    } catch (err) {
      setState({ kind: "error", message: err instanceof Error ? err.message : "Unknown error", checkedAt: new Date() });
    }
  }, [load]);

  useEffect(() => {
    // Initial load on mount: fetch, then set state when it resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload();
  }, [reload]);

  return { state, reload };
}
