# Phase 2 report — Database foundation

Date: 2026-12-24 · Branch: `phase-2/database`

## Objective

A real, tested PostgreSQL schema for users, departments, agents, roles and permissions, audit logs and notifications, with migrations, seed data for 7 departments and 5 AI employees, and a repeatable database initialization process.

## Implemented

- `apps/api/app/models/` — `base.py` (UUID PK, timestamps, naming convention), `identity.py` (users, roles, permissions, user_roles, role_permissions), `organization.py` (departments, agents), `activity.py` (audit_logs, notifications).
- `database/migrations/` — new `env.py` (URL from settings, online/offline), `script.py.mako`, `versions/0001_initial_schema.py` with constraints, indexes, `updated_at` trigger and append-only audit-log trigger. `alembic.ini` rewritten (no credentials in it).
- Removed: old `database/models.py` and `initial migration.py` (never ran; Phase 0 tests T4/T5).
- `apps/api/app/db/init.py` — create database if missing, migrate, seed; `--status`, `--no-seed`, `--sql`. `apps/api/app/db/seed.py` — idempotent, non-destructive seeds + audit entry.
- Seeds: `database/seeds/departments.json`, `database/seeds/roles.json`, `ai/employees/employees.json`, `ai/prompts/*.md` (5 role prompts + shared honesty/approval rules).
- `database/schema.sql` (generated from migrations).
- API: `GET /api/v1/system/overview`; engines closed on shutdown (`dispose_engines`, lifespan).
- Frontend: "Database contents" card (schema version, row counts, clear errors); reusable `useApi` hook.
- Scripts: `scripts/db-init.ps1`; `setup.ps1`/`test.ps1` find the venv on Windows and Linux (so they could be executed in this test environment).
- Docs: `docs/database.md`, `docs/setup.md` (database steps, troubleshooting, working-copy rules), README, architecture, roadmap.

## Tests executed (Linux, Python 3.13, Node 22, PostgreSQL 16 with password authentication)

| # | Command / scenario | Result |
|---|---|---|
| 1 | `pytest -W error -rA` — 37 tests (13 foundation, 23 database, 1 schema.sql) | PASS 37/37, 0 skipped; 5 consecutive runs stable |
| 2 | Migration creates exactly the 9 tables + `alembic_version` | PASS |
| 3 | Autogenerate diff between models and migration is empty | PASS |
| 4 | `upgrade head` → `downgrade base` (tables and functions gone) → `upgrade head` again | PASS |
| 5 | Seeds: 7 departments, 5 agents in the right departments, ceo=12 / viewer=4 permissions; second run inserts 0 | PASS |
| 6 | Constraints: duplicate / upper-case / malformed email, bad agent status, key, initials, JSON type, unknown department, bad severity | PASS (all rejected by PostgreSQL) |
| 7 | Department with employees cannot be deleted (RESTRICT) | PASS |
| 8 | Deleting a user removes roles + notifications, keeps audit entry with `actor_label` | PASS |
| 9 | Audit log: UPDATE, DELETE, TRUNCATE rejected | PASS |
| 10 | `updated_at` changes on raw-SQL UPDATE | PASS |
| 11 | `/system/overview`: data, empty database ("not created"), database down (503, no secret in body) | PASS |
| 12 | Found and fixed: intermittent `ResourceWarning` (pooled connections left open) → engine registry + dispose on shutdown/after each test | PASS after fix |
| 13 | Path with spaces `/tmp/sp/PrimeBitWeb AI Company OS`: `setup.ps1`, `db-init.ps1` (wrong password → clear error, exit 1; right password → created, migrated, seeded; second run → nothing new; `-Status`), `test.ps1` → "All checks passed" | PASS (PowerShell 7 on Linux) |
| 14 | Browser from that folder: Backend + Database connected, schema "0001 (up to date)", departments 7, AI employees 5; mobile 390 px no overflow; PostgreSQL stopped → clear message | PASS |
| 15 | ESLint, `tsc --noEmit`, `next build`, PowerShell parse of 5 scripts | PASS |
| 16 | Fresh `git clone` of the pushed branch into `PrimeBitWeb AI Company OS`, empty PostgreSQL server: `setup.ps1` → `db-init.ps1` (created, migrated, seeded) → `test.ps1` | PASS — 37/37, "All checks passed" |

Not tested on Windows itself: `db-init.ps1` and the Phase 2 page (the CEO's run is the Windows test). `dev.ps1` unchanged since Phase 1.

## Known issues

- `/api/v1/system/overview` is public (counts only, no personal data) until authentication in Phase 3.
- No user account exists yet; the CEO user and password are created in Phase 3.
- AI employees are profiles only (`draft`, no model/tools) until Phases 6–7.
- On the status page, each card refreshes only itself ("Check again" vs "Refresh").
