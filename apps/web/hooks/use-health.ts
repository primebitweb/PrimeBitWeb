"use client";

import { useCallback, useEffect, useState } from "react";
import { getHealth, type HealthResponse } from "@/lib/api";

type State =
  | { kind: "loading" }
  | { kind: "ready"; data: HealthResponse; latencyMs: number; checkedAt: Date }
  | { kind: "error"; message: string; checkedAt: Date };

export function useHealth() {
  const [state, setState] = useState<State>({ kind: "loading" });

  const check = useCallback(async () => {
    setState({ kind: "loading" });
    const started = performance.now();
    try {
      const data = await getHealth();
      setState({ kind: "ready", data, latencyMs: Math.round(performance.now() - started), checkedAt: new Date() });
    } catch (err) {
      setState({ kind: "error", message: err instanceof Error ? err.message : "Unknown error", checkedAt: new Date() });
    }
  }, []);

  useEffect(() => {
    // Initial check on mount: fetch, then set state when it resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void check();
  }, [check]);

  return { state, check };
}
