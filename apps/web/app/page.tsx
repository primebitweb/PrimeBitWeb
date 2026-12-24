import { BackendStatus } from "@/components/backend-status";

const now = [
  "FastAPI backend with settings from .env, request logging and safe error responses",
  "Health endpoint that checks the PostgreSQL connection",
  "This Next.js frontend talking to the backend",
];

const next = [
  "Phase 2 — database: users, departments, agents, roles and permissions, audit logs, notifications",
  "Phase 3 — sign-in and permissions",
  "Phase 4 — dashboard, Arabic/English and dark/light themes",
];

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 px-6 py-16">
      <p className="text-xs font-semibold uppercase tracking-widest text-blue-600 dark:text-blue-400">
        Phase 1 · Project foundation
      </p>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">PrimeBitWeb AI Company OS</h1>
      <p className="mt-3 max-w-xl text-zinc-600 dark:text-zinc-400">
        The foundation is running. This page confirms that the frontend can reach the backend and that the backend can
        reach the database.
      </p>

      <div className="mt-10">
        <BackendStatus />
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
