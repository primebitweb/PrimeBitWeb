# Architecture

Status: Phase 5 — Departments module. Sections marked *planned* do not exist in code yet.

## Overview

```
Browser ──► Next.js (apps/web, :3000) ──HTTP/JSON──► FastAPI (apps/api, :8000) ──► PostgreSQL (:5432)
                                                         │
                                                         └──► AI providers via LangGraph   (planned, Phase 6+)
```

- The frontend talks to the backend only through the REST API under `/api/v1`.
- The backend is the only component with database access and, later, the only one holding AI-provider keys.
- Claude Desktop is a development assistant, not part of the running system.

## Backend (`apps/api`)

| Module | Responsibility |
|---|---|
| `app/main.py` | `create_app()` factory: CORS, request logging, JSON error handler, routers |
| `app/core/config.py` | Settings from environment variables and the root `.env` (pydantic-settings) |
| `app/core/logging.py` | Log format; middleware that logs every request with duration and an `X-Request-ID` |
| `app/core/database.py` | SQLAlchemy engine registry (psycopg 3), session factory, connection check |
| `app/core/security.py` | Argon2id hashing, password policy, session tokens |
| `app/core/deps.py` | `get_db`, `get_auth` (session cookie → user, roles, permissions), `require_permission(...)` |
| `app/core/audit.py` | Writes audit entries with actor, IP and request id |
| `app/api/v1/auth.py` | login, logout, me |
| `app/api/v1/audit_logs.py` | `GET /api/v1/audit-logs` (cursor paging, action filter) |
| `app/cli.py` | `create-user`, `set-password`, `list-users`, `ai-test` (one real request to the configured provider) |
| `app/ai/providers.py` | Provider layer: `OpenAICompatibleProvider` (FreeLLMAPI and any OpenAI-compatible server) over `urllib` — chat completions, model list, error mapping to stable codes, key redaction |
| `app/ai/client.py` | `complete()`: the only way to ask the AI — pause / emergency stop / daily limits, execution log in its own transaction, structured (JSON) answers validated with pydantic and corrected once; `set_ai_pause()` |
| `app/api/v1/ai.py` | AI status, connection test, models, execution log, pause |
| `app/ai/tools.py` | Read-only tools for AI employees (tasks, projects, leads, approvals, clients, activity), each tied to one agent permission; `run_tools()` runs the assigned and permitted ones and keeps their results |
| `app/ai/webcheck.py` | Reads a lead's public website safely (Phase 9.3, standard library only): public addresses only and the connection goes to the checked IP, redirects re-checked, robots.txt respected, same-site pages, HTML only, size and time limits |
| `app/ai/siteaudit.py` | Technical review of a client's public WordPress site (Phase 9.4, on webcheck): WordPress/WooCommerce versions, theme and plugins with versions, security headers, PHP version leaks, http→https, speed and SEO signals — only what a visitor's browser receives |
| `app/ai/defaults.py` | Compare / restore an AI employee's default tools, permissions and memory (`ai/employees/employees.json`) |
| `app/ai/runtime.py` | AI employee runtime. Each employee with a runtime has a **profile** (`PROFILES`): its task kinds, which tools each kind reads, and its report schema (Executive Assistant: `ExecutiveReport`; Project Manager, Phase 9.1: `ProjectReport` with project health, blockers, suggested owners and a plan; Sales Manager, Phase 9.2: `SalesReport` with next step per lead, follow-ups, performance, strategy and drafts; Sales Researcher, Phase 9.3: `ResearchReport` with sourced facts, five qualification criteria, opportunities and first-call questions; WordPress Developer, Phase 9.4: `DevReport` with findings, a plan with hours, code drafts and a test plan). For every task: checks → tools → `complete()` with a structured `ExecutiveReport` → verification of references → approval requests for permitted proposals only → report memory |
| `app/workflows/definitions.py` | Workflow steps as validated types (`agent_task`, `notify`, `approval`, `announce`), `{{steps.key.field}}` templates, conditions, which errors are worth retrying |
| `app/workflows/engine.py` | Runs one workflow run as a LangGraph graph (one node per step) with checkpoints in PostgreSQL; every step records status, output, attempts and errors in `workflow_run_steps`; an approval step pauses the run (`interrupt`) until the decision |
| `app/workflows/finance.py` | Phase 11.1 workflow steps done by the platform, no AI and no tokens: `finance_check` (overdue, due soon, quotations expiring or expired yesterday, with a report in English and Arabic) and `monthly_invoices` (drafts this month's invoice for each monthly plan billed last month, once per plan per month); they act for the workflow's owner and need `invoices.read` / `invoices.manage` |
| `app/core/email.py` | Email (Phase 11.2): SMTP sending (STARTTLS / SSL, timeout) with clear error codes, the look of an email (RTL for Arabic), notification emails in the reader's language, the outbox delivered by the worker with retries after 1, 5 and 30 minutes (4 attempts); nothing is sent during the emergency stop |
| `app/core/documents_email.py` · `app/api/v1/document_email.py` | Quotations and invoices to clients by email (Phase 11.3): the document written into the email (HTML with inline styles, RTL for Arabic, plus text) under an editable message in the document's language; sent only after `confirm: true` from the send dialog, right away (the answer says whether it went), with CC, a hidden copy to the sender and Reply-To = `COMPANY_EMAIL`; a draft quotation becomes sent; never during the emergency stop; history on the document; audited |
| `app/api/v1/email.py` | Email status (no password) and a test email; `settings.manage` |
| `app/workflows/worker.py` | Background thread in the API process: makes the scheduled runs (one per time slot, no catch-up), starts queued runs, retries later, resumes runs whose approval was decided, recovers runs left running; does nothing during the emergency stop |
| `app/api/v1/workflows.py` | Workflows (on/off, schedule, run now), runs (list, detail, cancel, retry), engine state |
| `app/db/alembic_filter.py` | Tells Alembic to leave LangGraph's own checkpoint tables alone |
| `app/api/v1/services.py` | Services and packages catalog (Phase 10.1): list with search and filters, create, update (prices replace the list, one per currency), hide/show, delete; audited |
| `app/api/v1/quotations.py` | Quotations (Phase 10.2): for a client or a lead, lines from the catalog (name and price copied) or typed, totals computed by the platform (subtotal − discount + tax; monthly/yearly lines also summed), draft → sent → accepted / rejected / cancelled, copy, delete drafts, start from a Sales Manager draft (SRV- codes priced from the catalog); audited. The platform never sends a quotation |
| `app/api/v1/invoices.py` | Invoices and payments (Phase 10.3): internal records (not official e-invoices); from an accepted quotation in full or by stage (the stages of one quotation can't pass 100%, the last takes exactly what is left), or written by hand; draft → issued (locked) / cancelled (only with no payments); payments on issued invoices, never more than the balance; paid / partial / unpaid and overdue computed; owed and overdue per currency; audited |
| `app/api/v1/reports.py` | Financial reports (Phase 10.4): read-only summary for a period, per currency and never converted — collected (payments by date), invoiced (issued invoices by date), still owed and overdue (today), per month, who owes most, quotations written and win rate, services sold (accepted quotations), payment methods |
| `app/api/v1/agent_tasks.py` | Runtime info and metrics, tasks (give / list / detail), memory (notes, report summaries) |
| `app/api/v1/dashboard.py` | `GET /api/v1/dashboard/summary` (real counts; blocks by permission) |
| `app/api/v1/departments.py` | Departments CRUD |
| `app/api/v1/users.py` | `GET /api/v1/users` (read-only, for choosing a manager) |
| `app/api/v1/router.py` | Mounts all v1 routes |
| `app/api/v1/health.py` | `GET /api/v1/health` |
| `app/api/v1/system.py` | `GET /api/v1/system/overview` (schema revision, row counts) |
| `app/models/` | SQLAlchemy models: `identity` (users, roles, permissions), `organization` (departments, agents), `activity` (audit logs, notifications) |
| `app/db/init.py`, `app/db/seed.py` | Create database, run migrations, seed; `--status`, `--sql` |

Decisions:

- **Sync SQLAlchemy with psycopg 3.** One driver for the app and Alembic, Windows wheels for Python 3.11–3.13, no compiler needed. FastAPI runs sync DB work in its thread pool.
- **API starts without a database.** Health reports `status: degraded` and `database: unavailable` with only the error type — never the URL or password.
- **Explicit CORS origins.** `*` cannot be combined with credentials (needed for auth in Phase 3).
- **Errors never leak internals.** Unhandled exceptions return `{"error": {"code": "internal_error", "request_id": ...}}`; details go to the log with the same request id.
- **No placeholder endpoints.** Routes appear only with real storage and tests.
- **AI employee instructions = role part + shared rules.** Only the role part is editable; the backend always appends the current `ai/prompts/_shared-rules.md` (and drops a pasted copy), so the honesty and approval rules cannot be removed (`app/ai/policy.py`).
- **Phone numbers** (`app/core/phone.py`): validated with Google's libphonenumber rules for the chosen country (length and prefix), stored as E.164 (`+201001234567`). The API accepts `+…`/`00…` numbers, or a national number with `phone_country` (e.g. `EG`). The browser uses the same rules (`libphonenumber-js/max`) for instant feedback; the API decides.
- **Leads never contact anyone.** The activity log is what a person records after doing it. Sending emails or messages by AI employees comes in later phases, behind CEO approval.
- **"Today" is the company's day** (`COMPANY_TIMEZONE`, default Africa/Cairo; `tzdata` ships the time-zone data Windows lacks).
- **Project progress is measured, not typed**: the share of milestones marked done (no milestones → no progress shown). Project numbers (`PRJ-0001`) come from a database sequence and are never reused.
- **Clients with projects cannot be deleted** (database RESTRICT + 409 `client_has_projects`); their status is set to "former" instead.
- **Tasks have one level of subtasks.** A subtask always lives in its parent's project; tasks of a deleted project are deleted with it. Assignees are people for now; AI employees get tasks once they can work (Phase 7+). Changing a task needs `tasks.manage` (no "own task only" rule yet).
- **Notifications are written with the change they report** (`app/core/notify.py`, same transaction): never to the person who did it, only to active users with permission to open what they link to. Reminders (task overdue / due today, lead follow-up, approval expiring) are created when the bell, the notifications page or the dashboard is opened, once per user and key (`dedupe_key`), until background jobs exist (Phase 8). In-app only — nothing is emailed or messaged.
- **AI behind one door.** Agents never call a provider directly; `complete()` checks the switches and limits, logs every attempt and validates structured answers. Providers are swappable through `.env` (`AI_PROVIDER`, `AI_BASE_URL`, `AI_MODEL`) without touching agent code; an agent's own `model_name` overrides the default model. No new dependency: HTTP with the standard library.
- **AI employees: the runtime fetches, the model writes, the platform checks.** The runtime runs the employee's permitted read-only tools and gives their results to the model as data, asks for a structured report, then checks it (references must exist in that data; proposed external actions become approval requests only with permission). The model never calls tools or acts by itself. Tasks given from the page run while the request waits; scheduled and background work goes through workflows.
- **Workflows (Phase 8): LangGraph for the steps, PostgreSQL for the truth.** Each run is a LangGraph graph with a Postgres checkpointer (`langgraph-checkpoint-postgres`, tables created by `db-init`), so a run that waits for an approval or a retry continues exactly where it stopped, even after a restart. LangGraph re-runs an interrupted step from its start, so every step is idempotent: it checks its own `workflow_run_steps` row first (an approval is requested once, a share is sent once). The engine is a thread inside the API (no extra service, no Docker); `WORKFLOW_WORKER=false` turns it off. Workflows are definitions in `ai/workflows/workflows.json`, seeded **switched off**; the CEO turns them on. A scheduled time that passed while the engine was off is not caught up.
- **Project Manager (Phase 9.1): the AI drafts, people decide.** A project review or question about one project reads only that project (`project.detail`) and the team's workload (`team.workload`); a review of all projects reads the company lists. A plan is stored on the task and added to the project only when someone who manages projects and tasks presses "Add to project" — the AI itself never creates milestones or tasks. Suggested owners must be people in the team (others are flagged and never assigned).
- **Sales Manager (Phase 9.2): drafts, never sends.** A lead strategy reads only that lead and its history (`lead.detail`); a pipeline review reads the open leads (`leads.pipeline`, `leads.overview`). Contact details never reach the model. Proposals and messages are drafts with a copy button; if the CEO ever grants a sending permission, a suggestion becomes an approval request whose **target is taken from the lead's record by the platform**, never from the model (no chosen lead → no target → stays a draft). Amounts in drafts that are not in the data are flagged: there is no price list in the platform, so the model must not invent prices.
- **Sales Researcher (Phase 9.3): research what we already have, from public pages, with sources.** Omar researches and qualifies leads that are already in the platform, reading only the website saved on the lead (`website.check`, at most `RESEARCH_MAX_PAGES` pages). Finding new businesses (search engines, data providers) stays in the Lead Generation Center (Phase 13.1, formerly 11b.3), where the provider is chosen. Every fact cites a page that was read or the lead record; the qualification score is computed by the platform from five criteria, not written by the model. Laila's `lead.detail` carries Omar's latest research in short, so she builds on it without re-reading the site.
- **WordPress Developer (Phase 9.4): review and prepare, never change.** Youssef reviews the public website of a project's client (`site.audit`) and writes implementation plans for a requirement the CEO types (`implementation_plan`, which reads only the project and its latest audit — no site reading). Code is a draft for review, kept verbatim and never run; risky patterns are flagged. Hours are added up by the platform. A website change (`website.modify`) is not in his defaults; if granted it becomes an approval request whose target is the client's site from its record. No credentials to any client site exist in the platform.
- **Spending AI tokens only where needed.** Prompts are compact (no JSON-schema titles, compact JSON, empty values dropped, a short shape for the report); a workflow step that only rewrites the previous step's result runs without company data (`use_tools: false`); only temporary failures (provider busy, timeout, unreachable, paused) are retried, never a wrong answer from the model; a resumed or retried run never repeats a finished step.
- **Nothing external happens without an approval for that exact content.** `app/core/approvals.py` holds the queue, the emergency stop and `consume_approval()`, the guard every executor (Phase 7+) must call. See security.md.
- **No fake activity.** An AI employee can be `draft`, `paused` or `disabled`; `active` returns 409 `model_not_configured` until a model is connected in Phase 6. There are no tools yet, so `tools` only accepts `[]`.

### API (implemented)

| Method | Path | Description |
|---|---|---|
| GET | `/` | Service name, version and links |
| GET | `/api/v1/health` | `{status, service, version, environment, database: {status, error}, time}` |
| GET | `/api/v1/system/overview` | `{schema_revision, schema_head, schema_up_to_date, counts}`; signed in |
| POST | `/api/v1/auth/login` | `{email, password}` → sets session cookie, returns the user, roles and permissions |
| POST | `/api/v1/auth/logout` | revokes the session, clears the cookie (204) |
| GET | `/api/v1/auth/me` | current user, roles, permissions, session expiry |
| GET | `/api/v1/audit-logs` | `?limit=&cursor=&action=&entity_type=&entity_id=`; needs `audit.read` |
| PATCH | `/api/v1/auth/me` | `{full_name?, preferred_language?}`; audited |
| POST | `/api/v1/auth/change-password` | `{current_password, new_password}`; signs out other sessions; audited |
| GET | `/api/v1/departments` | `?q=&include_inactive=`; `departments.read` |
| GET | `/api/v1/departments/{key}` | department + its AI employees; `departments.read` |
| POST | `/api/v1/departments` | `{name_en, name_ar, key?, description?, sort_order?, manager_user_id?}` → 201; `departments.manage` |
| PATCH | `/api/v1/departments/{key}` | names, description, order, `is_active`, `manager_user_id`, `head_agent_id` (null clears); `departments.manage` |
| DELETE | `/api/v1/departments/{key}` | only if it has no AI employees (else 409 `department_not_empty`); `departments.manage` |
| GET | `/api/v1/users` | `?active_only=`; `users.read` |
| GET | `/api/v1/agents` | `?q=&department=&status=`; `agents.read` |
| GET | `/api/v1/agents/catalog` | permissions an AI employee can have (with `requires_approval`), tools (empty until Phase 6–7), statuses; `agents.read` |
| GET | `/api/v1/agents/{key}` | profile, responsibilities, `role_instructions` (editable part), `shared_rules` (read-only), permissions, tools, model; `agents.read` |
| POST | `/api/v1/agents` | `{name, job_title, department_key, name_ar?, job_title_ar?, key?, avatar_initials?, description?, responsibilities?, role_instructions?, permissions?}` → 201, always `draft`; `agents.manage` |
| PATCH | `/api/v1/agents/{key}` | profile, department (move), responsibilities, role instructions, permissions, status; `agents.manage` |
| DELETE | `/api/v1/agents/{key}` | only `draft` or `disabled` (else 409 `agent_in_use`); `agents.manage` |
| GET | `/api/v1/clients` | `?q=&status=&source=&owner=<user id or none>&sort=name|recent&limit=1..100&offset=` → `{items, total, limit, offset}`; `clients.read` |
| GET | `/api/v1/clients/{id}` | full client record with account manager and creator; `clients.read` |
| POST | `/api/v1/clients` | `{name, contact_name?, email?, phone?, phone_country?, website?, country?, city?, industry?, source?, status?, preferred_language?, notes?, owner_user_id?}` → 201; `clients.manage` |
| PATCH | `/api/v1/clients/{id}` | any of the fields above (null clears optional ones); `clients.manage` |
| DELETE | `/api/v1/clients/{id}` | audited snapshot kept; `clients.manage` |
| GET | `/api/v1/leads` | `?q=&stage=<one, several comma-separated, or open>&source=&owner=&follow_up=overdue|today|week|none&sort=recent|follow_up|value|name&limit=1..200&offset=`; `leads.read` |
| GET | `/api/v1/leads/summary` | count and value (per currency) for each stage, open total, follow-ups overdue / due today (company time zone), next 5 due; `leads.read` |
| GET | `/api/v1/leads/{id}` | full lead with account manager, creator, converted client, activity count; `leads.read` |
| POST | `/api/v1/leads` | `{name, contact_name?, email?, phone?, phone_country?, website?, country?, city?, service?, source?, stage? (not won), estimated_value?, currency?, lost_reason?, notes?, next_follow_up_at? (with time zone), next_follow_up_note?, owner_user_id?}`; `leads.manage` |
| PATCH | `/api/v1/leads/{id}` | any field; lost needs `lost_reason`; won/lost clears the follow-up; a converted lead stays won; `leads.manage` |
| DELETE | `/api/v1/leads/{id}` | with its activities; `leads.manage` |
| GET / POST | `/api/v1/leads/{id}/activities` | log of calls, WhatsApp, emails, meetings, notes (newest first); a new entry cannot be dated in the future; read: `leads.read`, add: `leads.manage` |
| DELETE | `/api/v1/leads/{id}/activities/{activity_id}` | remove an entry recorded by mistake; `leads.manage` |
| GET | `/api/v1/projects` | `?q=<name, client name or PRJ-0001>&status=<one, several, or active>&client_id=<id or none>&manager=&type=&due=overdue|week&sort=due|priority|recent|name&limit=1..200&offset=`; `projects.read` |
| GET | `/api/v1/projects/summary` | count per status, active, overdue, due in 7 days, next 5 deadlines (company time zone); `projects.read` |
| GET | `/api/v1/projects/{id}` | project with milestones, progress, client, manager, department; `projects.read` |
| POST | `/api/v1/projects` | `{name, client_id?, type?, status?, priority?, description?, start_date?, due_date?, budget?, currency?, manager_user_id?, department_key?, milestones?: [titles]}`; `projects.manage` |
| PATCH | `/api/v1/projects/{id}` | any field; completed sets `completed_at`; `projects.manage` |
| DELETE | `/api/v1/projects/{id}` | only planning or cancelled (else 409 `project_in_use`); `projects.manage` |
| POST | `/api/v1/projects/{id}/milestones` | `{title, due_date?}` added at the end (max 50); `projects.manage` |
| PATCH / DELETE | `/api/v1/projects/{id}/milestones/{milestone_id}` | `{title?, due_date?, done?, move?: up|down}` / remove (positions closed up); `projects.manage` |
| GET | `/api/v1/tasks` | top-level tasks (`include_subtasks=true` for all); `?q=<title or TSK-0001>&status=<one, several, or open>&project_id=<id or none>&assignee=<id, me or none>&priority=&due=overdue|today|week&sort=due|priority|recent|title&limit=1..200&offset=`; `tasks.read` |
| GET | `/api/v1/tasks/summary` | per status, open, overdue, due today, next 5; `?mine=true` for tasks assigned to the caller; `tasks.read` |
| GET | `/api/v1/tasks/{id}` | task with project, parent, assignee and subtasks; `tasks.read` |
| POST | `/api/v1/tasks` | `{title, description?, project_id?, parent_task_id?, assignee_user_id?, status?, priority?, due_date?}`; a subtask takes its parent's project; `tasks.manage` |
| PATCH | `/api/v1/tasks/{id}` | any field; moving a task to another project moves its subtasks; a subtask cannot change project; `tasks.manage` |
| DELETE | `/api/v1/tasks/{id}` | with its subtasks; `tasks.manage` |
| GET | `/api/v1/approvals` | `?status=<one or several>&action=&mine=&q=<title or APR-0001>&sort=expiring|newest&limit=&offset=`; `approvals.read` |
| GET | `/api/v1/approvals/catalog` · `/summary` · `/{id}` | actions + risk; waiting count, high risk, expiring in 24h, emergency state; request with exact payload and fingerprint; `approvals.read` |
| POST | `/api/v1/approvals` | `{action, title, target, content, amount?, currency?, related_type?, related_id?, expires_in_hours?}`; `approvals.request` |
| POST | `/api/v1/approvals/{id}/approve` · `/reject` · `/cancel` | `{note?}` (reject needs it); see security.md |
| GET / POST | `/api/v1/system/emergency-stop` | `{active, reason}`; read: any signed-in user, change: `agents.control` |
| GET | `/api/v1/notifications` | your own, newest first; `?status=all|unread&category=approvals|tasks|leads|system&limit=&offset=`; total, unread, unread per category; `notifications.read` |
| GET | `/api/v1/ai/status` | provider, address (no credentials), model, key set or not, pause, emergency stop, today's usage and limits, last success / failure; `ai.read` |
| POST | `/api/v1/ai/test` | `{model?}` — real request asking for a structured answer; `{ok, reply, model_used, latency_ms, attempts, tokens}` or the error code with `run_id`; `settings.manage` |
| GET | `/api/v1/ai/models` | models the provider can serve now (FreeLLMAPI: `?available=true`); `settings.manage` |
| GET | `/api/v1/ai/runs` · `/api/v1/ai/runs/{id}` | execution log (`?status=&purpose=&limit=&offset=`), detail with previews; `ai.read` |
| POST | `/api/v1/ai/pause` | `{active, reason}`; `agents.control` |
| GET | `/api/v1/agents/{key}/runtime` | can it work (runtime built, provider set up), model (own or company), tools assigned / permitted, memory on, 30-day metrics; `agents.read` |
| GET / POST | `/api/v1/agents/{key}/tasks` | list newest first · `{kind: daily_brief | weekly_report | question, question?}` runs the task and returns it (a failed task comes back with `status: failed` and the error code); refusals before starting are 409 (`agent_not_available`, `agent_not_active`, `ai_not_configured`, `agent_busy`); `agents.run` |
| POST | `/api/v1/agents/{key}/tasks/{id}/apply-plan` | `{milestones: [0, 1, …]}` — add the chosen milestones of a Project Manager's plan, with their tasks, to the project; once (409 `plan_already_applied`); owners matched to active people by exact name, others left unassigned; `agents.run` + `projects.manage` + `tasks.manage` |
| GET | `/api/v1/agents/{key}/tasks/{id}` | report, checks, the tool data it was given, approval requests, AI run; `agents.run` |
| GET / POST / DELETE | `/api/v1/agents/{key}/memory[/{id}]` | read (`agents.run`); add a note / forget (`agents.manage`) |
| GET | `/api/v1/workflows` · `/api/v1/workflows/{key}` | workflows with schedule, next and last run, steps and recent runs; `workflows.read` |
| PATCH | `/api/v1/workflows/{key}` | `{enabled?, trigger? (manual/daily/weekly/monthly), trigger_time?, trigger_weekday?, trigger_monthday? (1–28)}` — turning on makes you the owner (notices go to you, AI work uses your permissions; needs `agents.run` if it has AI steps); `workflows.manage` |
| POST | `/api/v1/workflows/{key}/run` | start now in the background (409 `workflow_already_running`); `workflows.manage` |
| GET | `/api/v1/workflows/runs` · `/api/v1/workflows/runs/{id}` | runs newest first (`?workflow=&status=`), a run with every step, output, attempts and links; `workflows.read` |
| POST | `/api/v1/workflows/runs/{id}/cancel` · `/retry` | cancel a waiting run (withdraws its pending approval) · retry a failed run from the failed step; `workflows.manage` |
| GET | `/api/v1/workflows/engine` | is the background engine running, last check, emergency stop; `workflows.read` |
| GET | `/api/v1/services` · `/api/v1/services/{id}` | catalog (`?q=&category=&active=&currency=`), hidden ones last; `services.read` |
| GET | `/api/v1/quotations` · `/api/v1/quotations/{id}` | list (`?q=&status=draft|sent|accepted|rejected|cancelled|open|expired&client_id=&lead_id=`), detail with lines, totals and the company details for printing; `quotations.read` |
| POST · PATCH · DELETE | `/api/v1/quotations` · `/api/v1/quotations/{id}` | write a draft, change a draft (`items` replace all), delete a draft; `quotations.manage` |
| POST | `/api/v1/quotations/{id}/status` · `/{id}/duplicate` · `/api/v1/quotations/from-task` | mark sent / accepted / rejected / cancelled; copy into a new draft; start a draft from a Sales Manager draft (`{task_id, draft}`); `quotations.manage` |
| GET | `/api/v1/invoices` · `/api/v1/invoices/{id}` | list (`?q=&status=draft|issued|cancelled|open|unpaid|partial|paid|overdue&client_id=&lead_id=&quotation_id=`) with `owed` and `overdue` per currency; detail with lines, payments, balance and the company's payment details; `invoices.read` |
| POST · PATCH · DELETE | `/api/v1/invoices` · `/api/v1/invoices/{id}` | write a draft, change a draft, delete a draft; `invoices.manage` |
| POST | `/api/v1/invoices/from-quotation` · `/{id}/issue` · `/{id}/cancel` · `/{id}/duplicate` | invoice an accepted quotation (`{quotation_id, percent}`), issue, cancel (no payments), copy into a new draft; `invoices.manage` |
| POST · DELETE | `/api/v1/invoices/{id}/payments` · `/{id}/payments/{payment_id}` | record a payment (`amount ≤ balance`, not in the future, method, reference), remove one recorded by mistake; `invoices.manage` |
| GET | `/api/v1/email/status` | how email is set up (host, port, security, sender, password set or not — never the password), counts and the latest 10 emails; `settings.manage` |
| POST | `/api/v1/email/test` | `{to?}` (empty = your notification address): sends now, answers `{ok, to, code, message}`; `settings.manage` |
| GET | `/api/v1/quotations/{id}/email-draft` · `/api/v1/invoices/{id}/email-draft` | the send dialog's start: client address, subject, message, the email's HTML, copy address, reply-to; `quotations.manage` / `invoices.manage` |
| POST | `/api/v1/quotations/{id}/email` · `/api/v1/invoices/{id}/email` | `{to, cc[≤5], copy_me, subject, message, confirm: true}` — quotation: draft or sent (a draft becomes sent); invoice: issued; 502 with the mail error code if it didn't go (nothing changes) |
| GET | `/api/v1/reports/finance` | `?from=&to=` (default: the last 12 whole months to today; at most 3 years); `finance.reports` |
| POST · PATCH · DELETE | `/api/v1/services` · `/api/v1/services/{id}` | add, change (`prices: [{currency, amount}]` replaces all), hide/show (`active`), delete; `services.manage` |
| GET | `/api/v1/notifications/unread` | unread count + latest few (`?latest=8`) for the bell |
| POST | `/api/v1/notifications/{id}/read` · `/unread` · `/api/v1/notifications/read-all?category=` | your own only (someone else's = 404) |
| POST | `/api/v1/leads/{id}/convert` | `{client_id?}`: create a client from the lead (409 `name_taken` / `email_taken` with the existing client so the UI can offer linking) or link an existing one; stage becomes won; `leads.manage` + `clients.manage` |
| GET | `/api/v1/dashboard/summary` | departments, AI employees, users, unread notifications, security (7 days), recent activity — each only with the matching read permission |

Security model: [security.md](security.md).
| GET | `/api/docs` | Swagger UI |

## Frontend (`apps/web`)

See [frontend.md](frontend.md) for identity, i18n, themes and page structure.

| Folder | Content |
|---|---|
| `app/` | App Router pages and layout |
| `components/` | UI components (`backend-status.tsx`) |
| `hooks/` | Client hooks (`use-health.ts`) |
| `lib/` | API client with timeout and typed errors (`api.ts`), public config (`config.ts`) |

The browser calls the API at the same address as the pages: `next.config.ts` forwards `/api/*` to `API_INTERNAL_URL` (default `http://127.0.0.1:8000`, read at build/start), with a 200 s timeout for slow AI calls. `NEXT_PUBLIC_API_URL` can still point the browser elsewhere; a localhost value is ignored on pages opened from another device (Phase 11.4). One address is what lets Tailscale serve the whole system from port 443.

## Database (`database/`)

See [database.md](database.md). Integrity rules live in PostgreSQL itself (check constraints, foreign keys with RESTRICT/CASCADE/SET NULL, triggers for `updated_at` and the append-only audit log), so they hold even for writes that bypass the API. Pooled connections are closed on API shutdown.

## Planned

| Phase | Adds |
|---|---|
| 9 | The remaining four AI employees, one at a time (each can then take part in workflows) |

## AI employees working on tasks (Phase 12.1)

`app/ai/work.py`: a task given to an AI employee gets outputs made from `task.detail` (a built-in tool) with a role text per employee and the `WorkReport` shape (summary, deliverable in Markdown, code drafts, assumptions, questions, next steps, risks, missing data). Outputs are queued (`task_outputs`) and made one at a time per employee by a background thread started when one is requested (`kick`); the workflow worker's tick also kicks the queue after a restart. Review creates the next version for "changes". Suggestions come from fixed word rules (`RULES`), not the AI.

## Projects follow their tasks (Phase 12.2)

`app/core/project_sync.py` runs after every task change (create, update, delete, an AI output approved with "close the task"): milestones with tasks follow them, a "planning" project starts when one of its tasks is worked on, and when the last task is done the people with `projects.manage` get `project.ready_to_close`. Each automatic change is audited with `automatic: true` and the task that caused it. Project progress = top-level tasks done / tasks (milestones when there are no tasks).

## Team leaders (Phase 12.3)

`app/core/team_leads.py` (rules, no AI): a department's tasks are those its AI employees work on, plus unassigned ones whose words point to it. `followup()` hands the unassigned ones that are overdue or due within 2 days to a team member (`pick_member`: the word rules limited to the team, else the leader), optionally queues outputs for overdue tasks with none yet (`auto_start`), and returns the lists for the report. `run_all()` does every department with a leader and builds the short EN/AR report. Used by `GET/PUT /departments/{key}/team`, `POST /departments/{key}/followup` and the workflow step `team_leads` (seeded workflow `team-leads-daily`).

## Handoffs between departments (Phase 12.4)

`app/core/stages.py` loads the templates (`ai/stages/templates.json`, validated with pydantic), copies a template's stages into `task_stages`, and starts the first one: the department's team leader (`team_leads.team`/`pick_member`, or the template's named AI employee) takes it and the task's AI employee follows. Each output is tagged with its stage (`task_outputs.stage_id`). Approving the current stage's output (`POST /tasks/{id}/outputs/{oid}/review`) finishes it and starts the next (`finish_active`), optionally queuing the next output (`start_next`). `task.detail` gives the AI employee the current `stage` (what to deliver), `previous_stages` with their approved outputs, and `next_stage`; `earlier_versions` are this stage's only. Endpoints: `GET /task-stage-templates`, `GET/PUT/DELETE /tasks/{id}/stages`, `POST /tasks/{id}/stages/skip`.

## New AI employees (Phase 12.5)

`marketing-specialist`, `support-specialist` and `finance-admin` are defined in `ai/employees/employees.json` and `ai/prompts/*.md`. Each has a runtime profile with the `question` kind, which uses the executive report shape and the employee's assigned tools. They also do `work_task` outputs: their role text is in `app/ai/work.py` `ROLES`, and `WORK_TOOLS` adds a tool to `task.detail` (`services.catalog` for Mariam, `finance.overview` for Mona). Their hand-out words come first in `RULES`, because those words are specific. The new tool is `finance.overview`, under the new agent permission `finance.read`. The seed adds them as drafts and makes each one its department's default team leader. No migration was needed.

## Finding new leads (Phase 13.1)

`app/core/lead_finder.py` reads one city's box from Overture Maps' places GeoParquet with DuckDB: `httpfs` against `s3://overturemaps-us-west-2/release/<release>/theme=places/type=place/*`, with a `bbox` filter so only the needed row groups are fetched. The release comes from Overture's STAC catalog unless `OVERTURE_RELEASE` is set. The rows are kept as `data/overture/<release>/<city>-<box>.parquet`; `OVERTURE_PLACES_PATH` points to local files instead (tests).

Rules, no AI:
- industries are regex groups over `basic_category` / `taxonomy`;
- `place()` normalises the phone (E.164, by country), email, own website or social page, and scores per goal;
- `scan()` counts, `pick()` applies filters, known refs, duplicates (`leadkeys`), do-not-contact and limits;
- `import_places()` creates the leads; for "improve_website" campaigns, `analyze_leads()` runs the Phase 11b.2 analysis and rescores.

Jobs run one at a time in a thread (`run_job`); failures are saved on the campaign. A job older than 30 minutes counts as stopped. The API is in `app/api/v1/lead_campaigns.py`, and `python -m app.cli leads-pilot` is the dry run.

## Messages by AI employees (Phase 13.2)

`app/core/messaging.py`:
- `KINDS` maps each message kind to its employee and its recipient record.
- `queue()` checks the recipient (`resolve()`: email, do-not-contact, lead stage, unpaid invoice, project client, no open duplicate) and adds an `outbound_messages` row.
- A background queue (`process_queue` / `kick`, also from the workflow worker tick) runs `draft()`, which uses the AI with the `MessageDraft` schema.
- `ask_approval()` creates the `email.send` approval request, and auto-approves it in "auto" mode within the limit.
- `deliver()` uses the approval, sends through `app/core/email.send`, logs to `email_messages` (kind `message`), and updates the lead (stage, activity, follow-up).
- When an approval about a message is approved, rejected or withdrawn on the approvals page, `on_decided()` acts on it.

API: `app/api/v1/messages.py`. The unsubscribe link is `GET /api/v1/intake/unsubscribe`.

## Lead reports (Phase 13.3)

`app/core/lead_report.py` `build()` counts with SQL only:
- the cohort funnel of leads created in the period, overall and by source, industry and city (rows below 5 leads are not ranked);
- messages sent in the period, with how many of the leads written to replied since;
- campaigns and pipeline, as they are today;
- follow-ups and leads not contacted yet.

`summary_lines()` gives the weekly lines. The data comes from `GET /reports/leads` (`leads.read`). The workflow step `leads_report` is used by the seeded `leads-weekly` workflow (Sunday 09:20, off until turned on).
