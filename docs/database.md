# Database

PostgreSQL 16, SQLAlchemy 2 models in `apps/api/app/models`, Alembic migrations in `database/migrations`.
`database/schema.sql` is the full schema generated from the migrations (reference only; a test fails if it is stale).

## Commands (Windows PowerShell, from the project folder)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1           # create DB if missing, migrate, seed
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1 -Status   # schema revision and row counts
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1 -NoSeed   # migrate only
```

`db-init` is safe to repeat: it never deletes data, and seeds only insert rows whose `key` does not exist yet (edits made later in the app are kept).

Developer commands (inside `apps\api`, with `.venv` active):

```powershell
python -m alembic -c ..\..\alembic.ini current          # current revision
python -m alembic -c ..\..\alembic.ini revision --autogenerate -m "describe change"
python -m app.db.init --sql                            # regenerate database/schema.sql
```

## Tables

All tables use UUID primary keys (`gen_random_uuid()`), and `created_at` / `updated_at` with time zone. A trigger keeps `updated_at` current on every update, including raw SQL.

| Table | Purpose | Key rules |
|---|---|---|
| `users` | Human users (CEO first) | `email` unique, lower-case, must contain `@`; `preferred_language` ar/en; Argon2id `password_hash`; `failed_login_attempts` ≥ 0 and `locked_until` for lockout (0002) |
| `sessions` | Signed-in browsers (0002) | only the SHA-256 `token_hash` (unique); `expires_at > created_at`; `revoked_at` on sign-out; cascade on user delete |
| `roles` | Role definitions (`ceo`, `viewer`) | `key` unique slug; `is_system` for seeded roles |
| `permissions` | Permission keys (`departments.read`, …) | `key` unique slug |
| `user_roles` | User ↔ role | composite PK; cascade on user/role delete |
| `role_permissions` | Role ↔ permission | composite PK; cascade on role/permission delete |
| `departments` | Company departments | `key` unique slug (cannot change); English + Arabic names, each unique (English case-insensitive) (0003); `sort_order ≥ 0`; optional `manager_user_id` → users and `head_agent_id` → agents, both SET NULL (0003) |
| `agents` | AI employee profiles | `key` unique slug; `department_id` **RESTRICT** (a department with employees cannot be deleted); `status` draft/active/paused/disabled; JSON `responsibilities`, `tools`, `permissions` must be arrays, `memory_config` an object; initials 1–3 chars |
| `audit_logs` | Who did what, when | **append-only**: UPDATE / DELETE / TRUNCATE rejected by a trigger; only the automatic `SET NULL` of a deleted actor is allowed, `actor_label` keeps the name |
| `clients` | Client companies (0004) | `name` not blank and unique (case-insensitive); `email` unique when present (case-insensitive, stored lower-case); `status` active/on_hold/former; `source` referral/website/social_media/freelance_platform/outreach/event/other; `preferred_language` ar/en; `phone` only in international E.164 form, e.g. `+201001234567` (0005); `owner_user_id` and `created_by_user_id` → users, SET NULL |
| `leads` | Potential clients (0006) | `stage` new/contacted/qualified/proposal/won/lost (lost needs `lost_reason`); `estimated_value` ≥ 0 with `currency` EGP/USD/EUR/SAR/AED/KWD/QAR/GBP; `phone` E.164; `next_follow_up_at` + note; `converted_client_id` → clients SET NULL (a link needs `converted_at`); owner/creator → users SET NULL |
| `lead_activities` | Calls, WhatsApp, emails, meetings, notes on a lead (0006) | `kind` checked; `body` not blank; `occurred_at`; cascade with the lead; creator → users SET NULL |
| `projects` | Projects (0007) | `number` from `project_number_seq` (shown as PRJ-0001, never reused); `client_id` → clients **RESTRICT** (NULL = internal); `type`, `status` (planning/in_progress/on_hold/review/completed/cancelled), `priority` checked; `due_date ≥ start_date`; `completed_at` set exactly when completed; `budget ≥ 0` + currency; manager/creator → users and department → departments, SET NULL |
| `project_milestones` | Ordered steps of a project (0007) | `title` not blank; `position ≥ 0`; `done_at` set exactly when done; cascade with the project |
| `tasks` | Tasks and subtasks (0008) | `number` from `task_number_seq` (TSK-0001, never reused); `project_id` → projects **CASCADE** (NULL = standalone); `parent_task_id` → tasks CASCADE (not itself; one level enforced by the API); `status` todo/in_progress/review/done; `priority` checked; `completed_at` set exactly when done; assignee/creator → users SET NULL |
| `approval_requests` | Approval queue (0009) | `number` from `approval_number_seq` (APR-0001); `action` from the external-action catalog (plus the workflow-only `team.announce`, 0013); `risk` low/medium/high; `payload` JSONB + `payload_hash` (64 hex); `status` pending/approved/rejected/cancelled/expired/executed; at most one requester (user, AI employee or workflow run, SET NULL); rejected needs a note; related lead/client/project/task given together; `expires_at`; decision and execution times |
| `system_controls` | Company-wide switches (0009, 0011) | exactly one row (`id = 1`, created switched off); the emergency stop and the AI pause each need a reason while on |
| `agent_tasks` | Tasks given to AI employees (0012) | `number` from `agent_task_number_seq` (AGT-0001); `kind` daily_brief/weekly_report/question/project_review/project_plan (0014)/pipeline_review/lead_strategy (0015)/lead_research (0016)/site_audit/implementation_plan (0017) (a question and an implementation plan need text); `project_id` → projects SET NULL, the project a review or plan is about (0014); `lead_id` → leads SET NULL, the lead a strategy is about (0015); `status` running/succeeded/failed (finished needs a date, failed an error code, succeeded a report); `tools` (exact data given to the model), `report`, `checks`, `approval_ids`, `ai_run_id` (SET NULL), model, tokens, latency; at most one running task per employee (partial unique index) |
| `agent_memory` | What an AI employee remembers (0012) | `kind` note (written by a person) / report (summary of its own report, from a task, expires after 14 days); content 1–2000 characters; deleted with the employee |
| `ai_runs` | AI execution log (0011) | purpose, provider, model asked / used, `status` running/success/error/blocked (failures need an error code, finished runs a date), HTTP status, latency, tokens (≥ 0, only when reported: `usage_reported`), structured, attempts, input / output previews, requester (user or agent, SET NULL); indexes on start time and status. Never the API key |
| `workflows` | Workflow definitions (0013) | `key` unique; English + Arabic name and description; `steps` JSONB array (validated by the API); `trigger` manual/daily/weekly with `trigger_time` "HH:MM" (company time) and, for weekly, `trigger_weekday` 0–6 (0 = Monday); `enabled` needs an owner (`owner_user_id` → users, SET NULL) and `enabled_at`; `built_in` |
| `workflow_runs` | One run of a workflow (0013) | `number` from `workflow_run_number_seq` (WFR-0001); `workflow_id` SET NULL (key and name are kept); a snapshot of the steps; `trigger` manual/schedule with `scheduled_for` (unique per workflow and time slot: one run per slot); `status` queued/running/waiting_approval/waiting_retry/succeeded/failed/rejected/cancelled (finished needs a date, failed/rejected an error code, waiting_retry a `next_attempt_at`); requester → users SET NULL; `current_step`, `claimed_at` |
| `workflow_run_steps` | What each step did (0013) | unique (run, step key); `status` running/waiting/succeeded/failed/skipped; `attempts`; `output` JSONB; `errors` (one entry per failed attempt); links to the AI employee task and the approval request (SET NULL); cascade with the run |
| `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` | LangGraph's saved run state (Phase 8) | created and upgraded by LangGraph itself (`PostgresSaver.setup()`, called by `db-init`), not by Alembic; Alembic is told to ignore them |
| `services` | Services and packages catalog (0018) | `number` from `service_number_seq` (SRV-0001); `name` unique case-insensitive, `name_ar`; `category` website/online_store/landing_page/redesign/maintenance/seo/hosting/custom_development/other; `pricing` fixed/starting_from/hourly/monthly/yearly; descriptions en/ar; `includes` JSONB list; `delivery_days` 1–365; `active` (hidden = false); `sort_order`; creator SET NULL |
| `service_prices` | One price per currency for a service (0018) | unique (service, currency); currency from the lead currencies; `amount` NUMERIC(14,2) > 0; cascade with the service |
| `quotations` | Quotations (0019) | `number` from `quotation_number_seq` (QUO-0001); `client_id` / `lead_id` (SET NULL) with the customer's name, contact, email and phone copied; `currency`, `language` (ar/en); `status` draft/sent/accepted/rejected/cancelled; `issue_date`, `valid_until` (≥ issue); `discount_type` none/percent/amount + `discount_value`; `tax_rate` 0–100 + `tax_label`; computed `subtotal`, `discount_amount`, `tax_amount`, `total`, `recurring_monthly`, `recurring_yearly`; `notes`, `terms`; `sent_at`, `decided_at`; `source_task_id` (AI draft) |
| `quotation_items` | Quotation lines (0019) | `position`; `service_id` (SET NULL) + `service_code`; `name`, `description`, `pricing` (as the catalog), `quantity` > 0, `unit_price` ≥ 0, `line_total`; cascade with the quotation |
| `invoices` | Invoices (0020) | `number` from `invoice_number_seq` (INV-0001); customer as on quotations; `quotation_id` (SET NULL) + `quotation_percent` (0–100]; `currency`, `language`; `status` draft/issued/cancelled; `issue_date`, `due_date` (≥ issue); discount and tax as on quotations; computed `subtotal`, `discount_amount`, `tax_amount`, `total`, `amount_paid` (0 ≤ paid ≤ total); `notes`, `terms`; `issued_at`, `cancelled_at` |
| `invoice_items` | Invoice lines (0020) | as `quotation_items`; cascade with the invoice |
| `payments` | Money received (0020) | `invoice_id` (RESTRICT); `amount` > 0; `paid_on`; `method` bank_transfer/instapay/vodafone_cash/cash/card/paypal/cheque/other; `reference`, `note`; recorded by |
| `notifications` | Per-user notifications | cascade on user delete; `type` (catalog in `app/core/notify.py`); `severity` info/success/warning/error; English `title`/`body` + `params` (JSONB) the interface turns into the reader's language; `link`; `entity_type`/`entity_id` together (0010); `dedupe_key` unique per user when set (reminders appear once); indexes: unread per user, newest per user; read ones older than 90 days are removed |

Relationships: `User.roles`, `Role.users`, `Role.permissions`, `Permission.roles`, `Department.agents`, `Agent.department`.

## Seed data

| Source file | Content |
|---|---|
| `database/seeds/departments.json` | 7 departments (English + Arabic) |
| `ai/workflows/workflows.json` | 4 built-in workflows (daily brief, weekly review, weekly projects review, weekly sales review), inserted switched off |
| `database/seeds/roles.json` | 33 permissions; roles `ceo` (all) and `viewer` (read-only). Running `db-init` on an existing database adds any new permission and its role links |
| `ai/employees/employees.json` | 8 AI employees and their departments (3 added in Phase 12.5) |
| `ai/prompts/*.md` | Role instructions; `_shared-rules.md` (honesty + CEO approval rules) is appended to every employee |

| Employee | Department |
|---|---|
| Nour — AI Executive Assistant | Executive Management |
| Omar — Sales Researcher | Sales & Business Development |
| Laila — Sales Manager | Sales & Business Development |
| Karim — Project Manager | Operations & Project Management |
| Youssef — WordPress Developer | Development & Engineering |

All five start with `status = draft`, no AI model, no tools and no permissions. Profiles, instructions and permissions are edited on the AI employees page (5.2); a model and tools come in Phase 6/7.

## Not yet created (added by later phases through new migrations)

deals, proposals, workflows, workflow_runs, agent_runs, agent_memory,  knowledge_base, documents, support_tickets, invoices, expenses, transactions, agent_metrics.

### Phase 11.1 (migration 0021)

- `workflows.trigger` can be `monthly`, with `trigger_monthday` (1–28, so every month has it; check `monthly_has_day`).
- `invoices.repeats_invoice_id` (SET NULL, indexed): the monthly draft was copied from last month's invoice by the `monthly-invoices` workflow; a plan is copied once per month.
- Two built-in workflows are seeded switched off: `finance-watch` (daily 09:00) and `monthly-invoices` (monthly, day 1, 09:30).

### Phase 11.2 (migration 0022)

- `email_messages`: the email outbox — `to_address`, `subject`, `body_text`, `body_html`, `kind` (test / notification), `status` (queued / sent / failed), `attempts`, `next_attempt_at`, `error_code`, `error_message`, `sent_at`, `user_id` and `notification_id` (SET NULL).
- `users.email_categories` (JSONB list, default `[]`: which notification categories are also emailed) and `users.notification_email` (empty = the sign-in email).

### Phase 13.2 (migration 0032)

- `outbound_messages`, one message per row:
  - code MSG-, kind, status, the employee;
  - exactly one of lead / client / invoice / project, plus the to address and name, and the language;
  - what the CEO asked, the subject and body, and the writer's notes;
  - links to the AI task, the approval request and the email outbox row;
  - whether it was automatic, the opt-out token, and the dates and errors.
- `agents.messaging` (JSONB; null = the employee doesn't send).
- `message` joins the agent task kinds, the email kinds and the approval related types.

### Phase 13.1 (migration 0031)

- `lead_campaigns`: code LCP-, name, goal (no_website / improve_website / partners), country (EG / SA), city and its box, industries, filters (contact required, minimum confidence, read websites), limits (per run 1–200, total 1–2000), active, imported count, the background job (idle / scanning / previewing / importing / failed, with its error), the Overture release used, and the last scan / preview / import results (JSONB).
- `leads.campaign_id` (SET NULL) and `leads.external_ref` (e.g. `overture:<id>`, unique when set). `public_data` joins the client and lead sources.

### Phase 12.4 (migration 0030)

- `task_stages`: a task's stages copied from a template (position, key, department, title / title_ar, what it delivers, the template's preferred AI employee, the AI employee who took it, status waiting / active / done / skipped, started / finished). One active stage per task (partial unique index); deleted with the task.
- `task_outputs.stage_id` (SET NULL): the stage a version was made for. `tasks.stage_template`: the template the task follows.

### Phase 12.3 (migration 0029)

- `departments.auto_assign` (default true) and `departments.auto_start` (default false): what the team leader (`departments.head_agent_id`, from Phase 2) does by itself. The migration (and the seed, on a new database) sets the default team leaders where none was chosen and the agent works in that department.

### Phase 12.2 (migration 0028)

- `tasks.milestone_id` (SET NULL when the milestone is deleted). The migration links tasks added from a Project Manager plan to their milestone (from the "Milestone: … · from AGT-…" line) and sets each milestone that has tasks to done exactly when all of them are.

### Phase 12.1 (migration 0027)

- `tasks.assignee_agent_id` (the AI employee working on it); `task_outputs` (one row per version: status queued / running / ready / failed / approved / changes_requested / rejected, the CEO's instructions for the version and review note, who reviewed and when; one open output per task); `agent_tasks.kind` gains `work_task` and `agent_tasks.work_task_id`. The output's content is the AI task's report (`agent_tasks.report`).

### Phase 11b.2 (migration 0026)

- `leads.analysis` (JSONB: the last analysis summary and suggested score) and `leads.analyzed_at`; `lead_findings.check_key` (findings made by a check — `site.*` from the website analysis, `omar.<task>.*` from Omar's report), unique per lead when set, so re-running replaces instead of duplicating.

### Phase 11b (migrations 0024, 0025)

- 0024 `push_subscriptions` (one per device: endpoint, p256dh, auth, device name, last success, failures; cascade with the user) and `users.push_categories`.
- 0025 leads: stages `researching`, `contact_prepared`, `responded`, `negotiation`, `not_relevant`; `priority` (low / normal / high), `score` 0–100 with `score_reasons` (JSONB), `scored_at`, `scored_by`; `industry`; `domain` (duplicate key, filled from existing websites); `found_url`, `found_at`; `assigned_agent_id`; `next_action`. New `lead_findings` (area, basis verified / ai_assessment / estimate / missing, statement, source_url — required when verified, collected_at, agent or person) and `do_not_contact` (kind email / phone / domain, normalised value, reason; unique per kind and value). Downgrading maps the new stages back to the nearest old ones.

### Phase 11.4 (no migration)

- Website messages are stored as `leads` (`source = 'website'`) or, for a repeat within 30 days, as a `lead_activities` note. The form's limits count `audit_logs` rows (`intake.received`, `intake.spam`) by time and `ip_address`, so no new table is needed. Notification type `lead.received` (category `leads`).

### Phase 11.3 (migration 0023)

- `email_messages.kind` also `quotation` / `invoice`; new `cc`, `entity_type`, `entity_id` (which document was sent; index `ix_email_messages_entity`).

