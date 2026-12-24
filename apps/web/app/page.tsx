import { BackendStatus } from "@/components/backend-status";
import { SignedInArea } from "@/components/signed-in-area";

const now = [
  "Sign-in with email and password (Argon2 hashing, HttpOnly session cookie, 12-hour sessions)",
  "Account lock after 5 failed sign-ins (15 minutes)",
  "Role permissions checked on every protected API endpoint (CEO, Viewer)",
  "Every sign-in, failure, lock and denied access written to the append-only audit log",
  "PostgreSQL schema with 7 departments and 5 AI employee profiles (draft, no AI model yet)",
];

const next = [
  "Phase 4 — dashboard layout, Arabic/English and dark/light themes",
  "Phase 5 — managing departments, AI employees, clients, projects, tasks",
  "Phase 6+ — connecting a real AI provider",
];

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 px-6 py-16">
      <p className="text-xs font-semibold uppercase tracking-widest text-blue-600 dark:text-blue-400">
        Phase 3 · Authentication and security
      </p>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">PrimeBitWeb AI Company OS</h1>
      <p className="mt-3 max-w-xl text-zinc-600 dark:text-zinc-400">
        Technical status page. Sign in to see the database contents and the security events recorded by the
        system.
      </p>

      <div className="mt-8">
        <SignedInArea>
          <BackendStatus />
        </SignedInArea>
      </div>

      <div className="mt-10 grid gap-6 sm:grid-cols-2">
        <section>
          <h2 className="text-sm font-semibold">Works now</h2>
          <ul className="mt-3 space-y-2 text-sm text-zinc-600 dark:text-zinc-400">
            {now.map((t) => (
              <li key={t} className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 flex-none rounded-full bg-emerald-500" aria-hidden="true" />
                {t}
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h2 className="text-sm font-semibold">Not built yet</h2>
          <ul className="mt-3 space-y-2 text-sm text-zinc-600 dark:text-zinc-400">
            {next.map((t) => (
              <li key={t} className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 flex-none rounded-full bg-zinc-400" aria-hidden="true" />
                {t}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </main>
  );
}
