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
| 10 | Business modules: 10.1 services catalog, 10.2 quotations, 10.3 invoices and payments, 10.4 financial reports | ✅ Approved 2026-12-30 |
| 11 | Integrations: 11.1 finance automations, 11.2 email, 11.3 quotations and invoices by email, 11.4 outside access (Tailscale) and website form → leads | ✅ Approved 2026-12-30 (email and phone access tested on the CEO's PC and iPhone) |
| 11b | Lead Generation Center, first part: 11b.1 foundation (stages, priority, score with reasons, findings with basis, no duplicates + merge, do-not-contact) + notifications with sound (CEO request); 11b.2 website analysis (+ retry fix, PR #39) | ✅ 11b.1 approved 2026-12-30 · 11b.2 done 2026-12-31 |
| **12** | **AI workforce — employees take on the company's tasks** (CEO request 2026-12-31; was "more AI employees"), one part at a time: | ✅ Done |
| 12.1 | Give a task to an AI employee (or "hand out the overdue ones"); the employee delivers an output on the task; the CEO approves, asks for changes (with a note, the employee redoes it) or rejects; every version kept; notification with sound when an output is ready | ✅ Approved 2026-12-31 |
| 12.2 | Projects follow their tasks (CEO request): tasks belong to milestones; a milestone with tasks is done when they all are; progress from tasks; a planning project starts when work starts; "ready to close" when everything is done (never closed by itself); a project's open tasks handed out to AI employees | ✅ Approved 2026-12-31 |
| 12.3 | A team leader per department (Sales: Laila, Operations: Karim, Engineering: Youssef, Executive: Nour) hands out the department's tasks, follows up overdue ones daily and reports to the CEO | ✅ Approved 2026-12-31 |
| 12.4 | Handoffs between departments: task stage templates (e.g. Sales → Operations → Engineering → Review → Delivery); approving a stage's output moves the task to the next department, whose leader assigns it | ✅ Approved 2026-12-31 |
| 12.5 | New AI employees for the empty departments: Mariam (Marketing), Hassan (Support), Mona (Finance & Admin, reads invoices / quotations / payments); support request stage template. More employees later, one at a time, from the real tasks | ✅ Approved 2026-12-31 |
| **13** | **Lead Generation Center, continued** ([vision](vision/lead-generation-center.md)) — was 11b.3–11b.5 | ✅ Done |
| 13.1 | Finding new leads in public data: Overture Maps places (chosen with the CEO: free, open license, storable), campaigns by city, industry and goal (no website / website to improve / partner companies), scan → preview → import, limits, no duplicates, do-not-contact respected | ✅ Approved 2026-12-31 |
| 13.2 | Messages to leads and clients by each employee's job (Laila: outreach and follow-ups; Hassan: support replies; Mona: payment reminders; Karim: delivery messages), each sent after CEO approval, or automatically within limits for an employee the CEO allows (CEO request 2026-12-31) | ✅ Approved 2026-12-31 |
| 13.3 | Lead generation reports: found → contacted → replied → won, messages, campaigns, industries and cities, today's follow-ups; weekly report workflow | ✅ Approved 2027-01-02 |
| **14** | **Final quality assurance**: a test that every route is protected, browser safety headers, package and secrets audits, full browser regression, speed with large data, database backups and restore (daily, automatic), operations guide | ✅ Approved 2027-01-02 |
| **15** | **After the plan: the "Later" list, one part at a time** (order proposed 2027-01-02: WhatsApp → reading the inbox → scheduled follow-ups → PDF attachments) | **In progress** |
| 15.1 | WhatsApp: the employees write a WhatsApp message (lead, client, invoice, project, or a campaign's mobiles); the CEO opens it in WhatsApp, sends it himself and marks it sent; landlines skipped; opt-out line; counted in the lead report | ✅ Approved 2027-01-02 |
| 15.2 | Reading the inbox (read-only IMAP): replies move the lead to responded and cancel waiting follow-ups, «إلغاء» answers go to do-not-contact, bounces mark the message, auto-replies are kept; a Replies page; only emails about us are kept | ✅ Approved 2027-01-02 |
| 15.3 | Scheduled follow-ups: Laila writes a follow-up by herself to leads who didn't answer after N days (at most M), same channel as the last message, working days and hours, stops on a reply; after the last one the CEO is asked to call or close | Done 2027-01-02, waiting for approval |
| Later | Ideas mentioned, not scheduled: PDF attachments for quotations/invoices, automatic monthly/yearly plans, Nour reading finance data, email digest, moving to a server + domain | — |

Numbering note: phases that are done keep their numbers (they appear in reports, PRs and migrations). Only the plan ahead was renumbered on 2026-12-31: the old "11b.3–11b.5" are now 13.1–13.3, and final QA moved from 13 to 14.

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
