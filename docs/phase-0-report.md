# Phase 0 report — Environment and repository preparation

Date: 2026-12-24 · Branch: `phase-0/environment-check`

## Where the checks ran

| Environment | What was checked | Result |
|---|---|---|
| GitHub `primebitweb/PrimeBitWeb` | read, branches, history, write (push of this branch) | read PASS, write PASS |
| Cloud build workspace (Linux) | tools, PostgreSQL, running the existing code | all checks below were executed here |
| CEO's Windows PC (8 GB RAM, 4 GB VRAM) | **not reachable from this session** | run `scripts/check-env.ps1` and send `scripts/env-report.txt` |

## Repository inspection

- Branches: `main` only. 4 commits, all uploads (`Initial commit` → `Add files via upload`).
- 8 files: `README.md`, `alembic.ini`, `apps/api/{__init__.py, main.py, api/v1/router.py}`, `database/models.py`, `database/migrations/env.py`, `database/migrations/versions/initial migration.py`.
- No `CLAUDE.md`, `.gitignore`, `.env.example`, dependency files, frontend, `ai/`, seeds, docs or tests.

## Tools in the build workspace

| Tool | Version |
|---|---|
| Python | 3.13.18 |
| Node.js / npm | 22.23.5 / 10.9.9 |
| Git | 2.43.0 |
| PostgreSQL | 16.15 (local test server started on demand) |
| FastAPI / SQLAlchemy / Alembic / Pydantic / Uvicorn | 0.168.4 / 2.1.10 / 1.20.1 / 2.14.4 / 0.58.0 (test virtualenv) |
| Docker | present here, **not assumed** for the CEO's PC |
| Ollama | not installed |
| PowerShell | 7.4 (used only to parse-check `scripts/check-env.ps1`) |

## Tests executed (existing code, unchanged)

| # | Command / scenario | Result |
|---|---|---|
| T1 | `python -c "import apps.api.main"` | **FAIL** — `ImportError: cannot import name 'api_router'` |
| T2 | Mount `router` under `/api/v1`, list OpenAPI paths | **FAIL** — paths are `/api/v1/v1/...` |
| T3 | `from database.models import Base` | PASS — 6 tables in metadata |
| T4 | `alembic upgrade head` on PostgreSQL 16 | **FAIL (silent)** — exits, creates 0 tables (env.py runs no migrations) |
| T5 | Run `upgrade()` of the initial migration directly on PostgreSQL 16 | **FAIL** — `relation "ai_employees" does not exist` |
| T6 | `scripts/check-env.ps1` parse + dry run (PowerShell 7) | PASS — 0 parse errors; output checked |
| T7 | GitHub read (`git ls-remote`, clone) | PASS |
| T8 | GitHub write (push branch `phase-0/environment-check`) | PASS — branch pushed (commit bce44ea) |

## AI provider (FreeLLMAPI / Ollama)

No provider configuration exists in the repository (no `.env`, no config, no endpoint documentation).
Nothing was assumed. The real endpoint, auth method and model names must come from the CEO's machine or the provider's documentation before Phase 6.

## Missing dependencies (for the CEO's PC — to confirm with `check-env.ps1`)

- PostgreSQL 16 (native Windows install, no Docker): `winget install PostgreSQL.PostgreSQL.16`
- Python 3.11+ and Node.js 20 LTS+ (versions unknown until the script runs)
- Python packages and the Next.js app are created in Phase 1.

## Defaults chosen (to be applied from Phase 1)

- Backend moves to `apps/api/app/...` as in the master prompt; existing code is migrated, not discarded.
- One PostgreSQL driver for app and migrations: `psycopg` 3 (`postgresql+psycopg://`), works on Windows without build tools.
- The existing initial migration has never run successfully anywhere, so Phase 2 replaces it with a fresh migration for the Phase 2 tables only.
- Every phase is delivered on its own branch with a Pull Request into `main`.
