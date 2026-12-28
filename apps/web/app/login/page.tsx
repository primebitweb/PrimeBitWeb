"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { LanguageToggle, ThemeToggle } from "@/components/shell/app-shell";
import { inputClass, useApiErrorText } from "@/components/ui";
import { ApiError, login } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

/** Only same-site paths are allowed as "next" (no open redirect). */
function safeNext(): string {
  if (typeof window === "undefined") return "/";
  const n = new URLSearchParams(window.location.search).get("next") ?? "/";
  return n.startsWith("/") && !n.startsWith("//") && !n.startsWith("/login") ? n : "/";
}

export default function LoginPage() {
  const { t } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errorText = useApiErrorText();
  // Read in the browser after load: the page is prerendered, so the URL isn't known at first render.
  const [ended, setEnded] = useState(false);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setEnded(new URLSearchParams(window.location.search).get("ended") === "1");
  }, []);

  // Already signed in -> go on.
  useEffect(() => {
    if (session.status === "authenticated") router.replace(safeNext());
  }, [session.status, router]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      session.setMe(await login(email, password));
    } catch (err) {
      setPassword("");
      setError(err instanceof ApiError && err.status === 422 ? t("invalidInput") : errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between bg-sidebar p-10 text-white lg:flex">
        <Image src="/logo-on-dark.svg" alt="PrimeBitWeb" width={1527} height={175} unoptimized className="h-6 w-auto self-start" priority />
        <div className="flex flex-col items-start">
          <p className="label !text-sidebar-fg">{t("appTagline")}</p>
          <p className="mt-4 w-fit text-start text-5xl font-bold leading-[1.05] tracking-tight" dir="ltr">
            Commerce.
            <br />
            <span className="text-mint">Technology.</span>
            <br />
            Growth.
          </p>
          <span className="rule mt-8" aria-hidden="true" />
          <p className="mt-6 max-w-md text-sidebar-fg">{t("signInSubtitle")}</p>
        </div>
        <p className="label !text-sidebar-fg/60">primebitweb.github.io</p>
      </div>

      <div className="flex flex-col px-6 py-6">
        <div className="flex items-center justify-between gap-2">
          <Image src="/logo-on-light.svg" alt="PrimeBitWeb" width={1527} height={175} unoptimized className="h-5 w-auto lg:invisible dark:hidden" />
          <Image src="/logo-on-dark.svg" alt="" width={1527} height={175} unoptimized className="hidden h-5 w-auto dark:block lg:dark:invisible" />
          <div className="flex items-center gap-1">
            <LanguageToggle />
            <ThemeToggle />
          </div>
        </div>

        <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">
          <h1 className="text-2xl font-semibold tracking-tight">{t("signInTitle")}</h1>
          <p className="mt-1 text-sm text-muted">{t("signInSubtitle")}</p>

          {ended && !error && (
            <p role="status" data-testid="session-ended" className="mt-6 border-s-2 border-mint bg-surface p-3 text-sm">
              {t("sessionEnded")}
            </p>
          )}
          <form onSubmit={onSubmit} className="mt-8 grid gap-4" noValidate>
            <label className="grid gap-1.5 text-sm font-semibold">
              {t("email")}
              <input type="email" name="email" autoComplete="username" dir="ltr" required value={email} onChange={(e) => setEmail(e.target.value)} className={`${inputClass} h-11`} />
            </label>
            <label className="grid gap-1.5 text-sm font-semibold">
              {t("password")}
              <input type="password" name="password" autoComplete="current-password" dir="ltr" required value={password} onChange={(e) => setPassword(e.target.value)} className={`${inputClass} h-11`} />
            </label>
            {error && (
              <p role="alert" data-testid="login-error" className="rounded-md bg-danger-soft p-3 text-sm text-danger">
                {error}
              </p>
            )}
            <button type="submit" disabled={busy || !email || !password} className="h-12 bg-primary text-sm font-semibold text-primary-fg transition hover:bg-mint hover:text-navy disabled:opacity-50 disabled:hover:bg-primary disabled:hover:text-primary-fg">
              {busy ? t("signingIn") : t("signIn")}
            </button>
          </form>
          <p className="mt-6 text-xs leading-relaxed text-muted">{t("noAccountHint")}</p>
        </main>
      </div>
    </div>
  );
}
