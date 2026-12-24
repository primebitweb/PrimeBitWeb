"use client";

import { createContext, useCallback, useContext, useMemo, useSyncExternalStore } from "react";
import { type Lang, type MessageKey, translate, translateDynamic } from "./i18n";

export type Theme = "light" | "dark" | "system";

const LANG_KEY = "pbw_lang";
const THEME_KEY = "pbw_theme";
export const DEFAULT_LANG: Lang = "ar";

/**
 * Runs in <head> before the page paints, so language direction and theme never flash.
 * Must stay in sync with applyLang / applyTheme below.
 */
export const PREFS_INIT_SCRIPT = `(function(){try{var d=document.documentElement;var l=localStorage.getItem('${LANG_KEY}');if(l!=='ar'&&l!=='en')l='${DEFAULT_LANG}';d.lang=l;d.dir=l==='ar'?'rtl':'ltr';var t=localStorage.getItem('${THEME_KEY}')||'system';var k=t==='dark'||(t==='system'&&matchMedia('(prefers-color-scheme: dark)').matches);d.classList.toggle('dark',k);d.style.colorScheme=k?'dark':'light';}catch(e){}})();`;

const listeners = new Set<() => void>();
function emit() {
  listeners.forEach((l) => l());
}
function subscribe(l: () => void) {
  listeners.add(l);
  const mq = window.matchMedia("(prefers-color-scheme: dark)");
  const onSystem = () => {
    if (readTheme() === "system") applyTheme("system");
    l();
  };
  mq.addEventListener("change", onSystem);
  return () => {
    listeners.delete(l);
    mq.removeEventListener("change", onSystem);
  };
}

function safeGet(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function safeSet(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable: preference lasts for this page only */
  }
}

function readLang(): Lang {
  const v = document.documentElement.lang;
  return v === "en" || v === "ar" ? v : DEFAULT_LANG;
}
function readTheme(): Theme {
  const v = safeGet(THEME_KEY);
  return v === "light" || v === "dark" ? v : "system";
}

function applyLang(lang: Lang) {
  const d = document.documentElement;
  d.lang = lang;
  d.dir = lang === "ar" ? "rtl" : "ltr";
}
function applyTheme(theme: Theme) {
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const d = document.documentElement;
  d.classList.toggle("dark", dark);
  d.style.colorScheme = dark ? "dark" : "light";
}

type Prefs = {
  lang: Lang;
  theme: Theme;
  setLang: (l: Lang) => void;
  setTheme: (t: Theme) => void;
  t: (key: MessageKey, vars?: Record<string, string | number>) => string;
  td: (key: string, fallback: string) => string;
};

const PrefsContext = createContext<Prefs | null>(null);

export function PrefsProvider({ children }: { children: React.ReactNode }) {
  // Server snapshot = defaults; the client value is read after hydration (no mismatch).
  const lang = useSyncExternalStore(subscribe, readLang, () => DEFAULT_LANG);
  const theme = useSyncExternalStore(subscribe, readTheme, () => "system" as Theme);

  const setLang = useCallback((l: Lang) => {
    safeSet(LANG_KEY, l);
    applyLang(l);
    emit();
  }, []);
  const setTheme = useCallback((t: Theme) => {
    safeSet(THEME_KEY, t);
    applyTheme(t);
    emit();
  }, []);

  const value = useMemo<Prefs>(
    () => ({
      lang,
      theme,
      setLang,
      setTheme,
      t: (key, vars) => translate(lang, key, vars),
      td: (key, fallback) => translateDynamic(lang, key, fallback),
    }),
    [lang, theme, setLang, setTheme],
  );
  return <PrefsContext.Provider value={value}>{children}</PrefsContext.Provider>;
}

export function usePrefs(): Prefs {
  const ctx = useContext(PrefsContext);
  if (!ctx) throw new Error("usePrefs must be used inside PrefsProvider");
  return ctx;
}
