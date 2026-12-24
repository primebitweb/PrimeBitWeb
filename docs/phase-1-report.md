# Phase 1 report — Project foundation

Date: 2026-12-24 · Branch: `phase-1/foundation`

## Objective

A clean, runnable project: FastAPI backend and Next.js frontend starting together, talking to each other, with settings, logging and database connection configuration. No tables, auth or AI yet.

## Implemented

Backend (`apps/api`):
- `app/main.py` — `create_app()` factory; CORS with explicit origins; request logging with `X-Request-ID`; JSON error handler that hides internals. (moved from `apps/api/main.py`)
- `app/core/config.py` — settings from env / root `.env`; password-masked DB URL for logs.
- `app/core/logging.py` — log format and request middleware.
- `app/core/database.py` — SQLAlchemy engine (psycopg 3), session factory, safe connection check.
- `app/api/v1/router.py`, `app/api/v1/health.py` — `GET /api/v1/health` with database status. Placeholder endpoints that returned fake data were removed. (router moved from `apps/api/api/v1/router.py`)
- `requirements.txt`, `requirements-dev.txt`, `pytest.ini`, `tests/test_foundation.py` (12 tests).

Frontend (`apps/web`): Next.js 16.5.3, React 19, TypeScript, Tailwind 4.
- `app/page.tsx`, `app/layout.tsx`, `app/globals.css` — status page.
- `components/backend-status.tsx`, `hooks/use-health.ts`, `lib/api.ts`, `lib/config.ts` — API client with timeout, loading / connected / degraded / unreachable states, "Check again".
- `.env.example`.

Project: `.env.example`, `.gitignore`, `scripts/setup.ps1`, `scripts/dev.ps1`, `scripts/test.ps1`, `README.md`, `docs/setup.md`, `docs/architecture.md`, roadmap update.

Not changed: `alembic.ini`, `database/models.py`, `database/migrations/*` (rebuilt in Phase 2).

## Tests executed (build workspace: Linux, Python 3.13, Node 22, PostgreSQL 16)

| # | Command / scenario | Result |
|---|---|---|
| 1 | `python -m pytest -rA -W error` (12 tests, warnings as errors) | PASS 12/12 |
| 2 | `npm run lint` | PASS |
| 3 | `npx tsc --noEmit` | PASS |
| 4 | `npm run build` | PASS |
| 5 | `uvicorn app.main:app --port 8000` + `npm run dev` together | PASS — both started, no startup errors |
| 6 | `curl /api/v1/health` with PostgreSQL up | PASS — `status ok`, `database ok` |
| 7 | Browser (Chromium): page loads, Backend API + Database "Connected" | PASS |
| 8 | Browser: PostgreSQL stopped → "Check again" | PASS — "Connected (degraded)", "Unavailable (OperationalError)" |
| 9 | Browser: API stopped → "Check again" | PASS — "Not reachable" + clear message |
| 10 | All dependencies have Windows wheels (Python 3.11/3.12/3.13, win_amd64) | PASS |
| 11 | PowerShell scripts parse (PowerShell 7.4) | PASS 4/4 |
| 12 | Fresh clone of the pushed branch: pip + `npm ci`, pytest, tsc, lint, build, both servers, browser | **First run FAIL**: `tsc` → `Cannot find name 'LayoutProps'` (type only generated after first `next dev`). Fixed with an explicit type; re-run PASS, browser shows Backend + Database "Connected", no console errors |

| 13 | CEO's Windows PC: `setup.ps1` + `dev.ps1`, page at localhost:3000 | PASS — Backend "Connected", Database "Unavailable" (PostgreSQL not installed yet, expected). Next.js showed 1 hydration warning |
| 14 | Reproduced that warning with a simulated browser extension adding attributes to `<html>`/`<body>`: 1 warning → added `suppressHydrationWarning` on those two tags → 0 warnings (with and without the extension) | PASS |

`setup.ps1` and `dev.ps1` were run by the CEO on Windows (test 13); `test.ps1` not yet run there.

## Known issues

- Alembic files still broken (Phase 0 findings) — intentionally untouched until Phase 2.
- No authentication: every endpoint is public until Phase 3 (only `/` and `/api/v1/health` exist).
- Interface is a technical status page in English; layout, Arabic/RTL and themes are Phase 4.
