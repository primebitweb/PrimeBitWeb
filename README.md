# PrimeBitWeb AI Company OS

A company operating system for PrimeBitWeb: one dashboard for the CEO, with AI employees that work under human supervision. Built phase by phase; each phase is tested and approved before the next one starts.

**Current state: Phase 5 — core company management, module 1: Departments.** See [docs/development-roadmap.md](docs/development-roadmap.md) for what exists and what is planned.

## Stack

| Part | Technology |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4 (`apps/web`) |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2, psycopg 3 (`apps/api`) |
| Database | PostgreSQL 16, Alembic migrations (from Phase 2) |
| AI | LangGraph + provider abstraction (from Phase 6) |

## Quick start (Windows PowerShell)

Needs Python 3.11+, Node.js 20.9+, Git and PostgreSQL 16. Full guide: [docs/setup.md](docs/setup.md).

```powershell
git clone https://github.com/primebitweb/PrimeBitWeb.git "PrimeBitWeb AI Company OS"
cd "PrimeBitWeb AI Company OS"
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1     # once: packages + .env
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1   # once per schema change: create/migrate/seed DB
powershell -ExecutionPolicy Bypass -File .\scripts\create-admin.ps1  # once: the CEO account
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1       # every time
```

- App: http://localhost:3000 (Arabic by default; sign in at /login)
- API docs: http://localhost:8000/api/docs
- Health: http://localhost:8000/api/v1/health

Run the automated checks: `powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1`

## Repository layout

```
apps/
  api/        FastAPI backend (app/core: settings, logging, database; app/api/v1: routes; tests/)
  web/        Next.js frontend (app/, components/, hooks/, lib/, public/)
  api/app/models   SQLAlchemy models;  api/app/db  init + seed
database/     Alembic migrations, seeds (JSON), schema.sql (generated)
ai/           AI employee definitions (employees/) and instructions (prompts/)
docs/         setup, architecture, roadmap, phase reports
scripts/      Windows PowerShell scripts: check-env, setup, db-init, create-admin, set-password, dev, test
.env.example  backend settings template (copy to .env)
```

Folders for agents' runtime, workflows and model configuration are added in the phase that needs them, not as empty placeholders.
