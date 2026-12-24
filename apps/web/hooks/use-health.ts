"use client";

import { getHealth } from "@/lib/api";
import { useApi } from "./use-api";

export function useHealth() {
  const { state, reload } = useApi(getHealth);
  return { state, check: reload };
}
