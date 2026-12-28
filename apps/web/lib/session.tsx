"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, getMe, logout as apiLogout, type Me, SESSION_ENDED_EVENT, updateMe } from "./api";
import { usePrefs } from "./prefs";

type SessionState =
  | { status: "loading" }
  | { status: "authenticated"; me: Me }
  /** `ended`: the session stopped while the app was open (expired, signed out elsewhere, account disabled). */
  | { status: "anonymous"; ended?: boolean }
  | { status: "error"; error: ApiError };

type Session = SessionState & {
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
  setMe: (me: Me) => void;
  can: (permission: string) => boolean;
};

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: "loading" });
  const { lang, setLang } = usePrefs();
  const syncedFor = useRef<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const me = await getMe();
      setState({ status: "authenticated", me });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setState({ status: "anonymous" });
      else setState({ status: "error", error: err instanceof ApiError ? err : new ApiError("Unknown error") });
    }
  }, []);

  useEffect(() => {
    // Initial session check on mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  // Any API call answering 401 means the session is over: leave the page for sign-in
  // instead of showing empty lists and English "Sign in required" errors.
  useEffect(() => {
    const onEnded = () => setState((s) => (s.status === "authenticated" ? { status: "anonymous", ended: true } : s));
    window.addEventListener(SESSION_ENDED_EVENT, onEnded);
    return () => window.removeEventListener(SESSION_ENDED_EVENT, onEnded);
  }, []);

  // Language sync, in one effect so the two directions cannot race:
  // right after sign-in the account's language wins; after that, changing the
  // language in the app saves it to the account.
  useEffect(() => {
    if (state.status !== "authenticated") return;
    const saved = state.me.preferred_language;
    if (syncedFor.current !== state.me.id) {
      syncedFor.current = state.me.id;
      if (saved !== lang) setLang(saved);
      return;
    }
    if (saved !== lang) {
      updateMe({ preferred_language: lang })
        .then((me) => setState({ status: "authenticated", me }))
        .catch(() => undefined);
    }
  }, [state, lang, setLang]);

  const signOut = useCallback(async () => {
    try {
      await apiLogout();
    } finally {
      syncedFor.current = null;
      setState({ status: "anonymous" });
    }
  }, []);

  const value = useMemo<Session>(
    () => ({
      ...state,
      refresh,
      signOut,
      setMe: (me: Me) => setState({ status: "authenticated", me }),
      can: (p: string) => state.status === "authenticated" && state.me.permissions.includes(p),
    }),
    [state, refresh, signOut],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}
