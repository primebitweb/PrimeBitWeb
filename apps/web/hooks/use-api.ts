"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/api";

export type ApiState<T> =
  | { kind: "loading" }
  | { kind: "ready"; data: T; latencyMs: number; checkedAt: Date }
  | { kind: "error"; message: string; status?: number; code?: string; checkedAt: Date };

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
      setState({
        kind: "error",
        message: err instanceof Error ? err.message : "Unknown error",
        status: err instanceof ApiError ? err.status : undefined,
        code: err instanceof ApiError ? err.code : undefined,
        checkedAt: new Date(),
      });
    }
  }, [load]);

  useEffect(() => {
    // Initial load on mount: fetch, then set state when it resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload();
  }, [reload]);

  /** Replace the loaded data without a loading flash (e.g. with the object a save returned). */
  const setData = useCallback((data: T) => setState({ kind: "ready", data, latencyMs: 0, checkedAt: new Date() }), []);

  return { state, reload, setData };
}
