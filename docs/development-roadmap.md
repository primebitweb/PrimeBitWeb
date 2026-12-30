# Development roadmap and progress checklist

Cycle for every phase: **Complete → Test → Verify → Fix → Document → Report → Wait for approval.**
A phase is only ticked after its tests were actually run and the CEO approved it.

| Phase | Scope | Status |
|---|---|---|
| 0 | Environment and repository preparation | ✅ Approved 2026-12-24 |
| 1 | Project foundation (structure, Next.js, FastAPI, settings, logging, DB config) | ✅ Approved 2026-12-24 (tested on CEO PC) |
| 2 | Database foundation (users, departments, agents, roles/permissions, audit logs, notifications + seeds) | ✅ Approved 2026-12-24 (tested on CEO PC) |
| 3 | Authentication and security | ✅ Approved 2026-12-24 (tested on CEO PC) |
| 4 | Basic frontend and dashboard | ✅ Approved 2026-12-24 |
| 5 | Core company management (one module at a time) | ✅ Approved 2026-12-28 (5.1–5.8) |
| 6 | AI infrastructure (provider abstraction, real provider test) | ✅ Approved 2026-12-28 (real request to FreeLLMAPI on the CEO PC) |
| 7 | First AI employee: Executive Assistant | ✅ Approved 2026-12-28 (3 real tasks with FreeLLMAPI on the CEO PC, all succeeded) |
| 8 | Workflow engine | ✅ Approved 2026-12-28 (real weekly review run WFR-0001 on the CEO PC) |
| 9 | Remaining four AI employees (one at a time) | ✅ Approved 2026-12-29 — 9.1 Project Manager, 9.2 Sales Manager, 9.3 Sales Researcher, 9.4 WordPress Developer, each tested on the CEO PC |
| 10 | Remaining business modules (one at a time: 10.1 services catalog, 10.2 quotations, 10.3 invoices and payments, 10.4 financial reports) | Done — 10.1 Services & packages catalog, 10.2 Quotations, 10.3 Invoices & payments, 10.4 Financial reports (10.4 waiting for approval) |
| 11 | Integrations and automation (one at a time: 11.1 finance automations, 11.2 email, 11.3 quotations and invoices by email, 11.4 external connections) | In progress — 11.1 Finance automations done; 11.2 Email done; 11.3 Quotations and invoices by email done; 11.4 Outside access (Tailscale) and website form → leads done, waiting for approval |
| 11b | AI Lead Generation & Growth Center — Egypt and KSA first ([vision](vision/lead-generation-center.md)), one part at a time: 11b.1 foundation (+ notifications with sound, CEO request), 11b.2 website analysis, 11b.3 finding leads from permitted sources (provider chosen with the CEO), 11b.4 Laila: outreach drafts and follow-ups through approvals, 11b.5 reports | In progress — 11b.1 done (with push notifications); 11b.2 website analysis done, waiting for approval |
| 12 | Expansion to 25 AI employees | Not started |
| 13 | Final quality assurance | Not started |

After every approved phase the app must run locally on Windows (PowerShell commands, local URLs, a test checklist, and a clear list of what works and what does not yet).

## Phase 0 findings (ticked = fixed and tested)

Verified by running the existing code against PostgreSQL 16 (see `docs/phase-0-report.md`):

- [x] `apps/api/main.py` imports `api_router`, but `router.py` defines `router` → the API cannot start (ImportError).
- [x] Routes are double-prefixed: `/api/v1/v1/...`.
- [x] `database/migrations/env.py` has no `run_migrations_online/offline` → `alembic upgrade head` silently does nothing.
- [x] `alembic.ini` uses `postgresql+asyncpg` with no host/password; `[handler_console]` section missing; unknown key `source_url`.
- [x] Initial migration creates `tasks` (FK → `ai_employees`) before `ai_employees` → fails on PostgreSQL.
- [x] Migration file name contains a space (`initial migration.py`).
- [x] `models.py` and the migration disagree (no FKs/relationships in models; `unique` only in models).
- [x] CORS `allow_origins=["*"]` with `allow_credentials=True` is rejected by browsers.
- [x] README says `npm install` for every app; the API is Python.
- [x] Missing `apps/web`, `.env.example`, `.gitignore`, Python dependency file, docs (Phase 1).
- [x] Missing `ai/`, `database/seeds` (Phase 2).
- [x] Current tables (projects, tasks, workflows…) are outside Phase 2 scope; Phase 2 starts with users, departments, agents, roles/permissions, audit logs, notifications.

## Phase 5 modules

| # | Module | Status |
|---|---|---|
| 5.1 | Departments | ✅ Approved 2026-12-24 |
| 5.2 | AI Employees management | ✅ Approved 2026-12-24 |
| 5.3 | Clients | ✅ Approved 2026-12-25 (phone-by-country follow-up in PR #8) |
| 5.4 | CRM and Leads | ✅ Approved 2026-12-25 |
| 5.5 | Projects | ✅ Approved 2026-12-25 |
| 5.6 | Tasks and Subtasks | ✅ Approved 2026-12-26 |
| 5.7 | Approvals | ✅ Approved 2026-12-28 |
| 5.8 | Notifications | ✅ Approved 2026-12-28 |
