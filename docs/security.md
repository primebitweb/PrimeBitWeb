# Security

Status: Phase 5 — Departments module. What is implemented and how it works.

## Sign-in

- Email + password. Email is case-insensitive (stored lower-case).
- Passwords are hashed with **Argon2id** (`argon2-cffi`, recommended parameters); hashes are upgraded automatically on sign-in if parameters change. Plain passwords are never stored or logged.
- Password policy for new passwords: at least 12 characters, at least 5 different characters, not a common password, must not contain the email name or the person's name.
- A wrong password and an unknown email return the **same** answer (`invalid_credentials`) and take the same time, so emails cannot be discovered.

## Sessions

- On success the API sets an **HttpOnly** cookie `pbw_session` (SameSite=Lax, Secure when `APP_ENV=production`) holding a 256-bit random token. JavaScript cannot read it.
- Only the **SHA-256 hash** of the token is stored (`sessions` table), so a database copy does not contain usable sessions.
- Sessions expire after `SESSION_TTL_HOURS` (12 by default). Sign-out revokes the session in the database; a replayed cookie is rejected.
- A session stops working immediately if the user is deactivated or the password is changed (`set-password` signs out every session).

## Brute-force protection

After `LOGIN_MAX_ATTEMPTS` (5) consecutive failures the account is locked for `LOGIN_LOCK_MINUTES` (15). While locked, even the correct password is refused with `account_locked` (HTTP 429). `scripts\set-password.ps1` unlocks it.

Not yet: limiting attempts per IP address across many emails (planned before any internet deployment).

## Permissions (RBAC)

- Users have roles; roles have permissions (`database/seeds/roles.json`).
- `ceo`: all 33 permissions. `viewer`: `users.read`, `departments.read`, `agents.read`, `clients.read`, `leads.read`, `projects.read`, `tasks.read`, `approvals.read`, `workflows.read`, `services.read`, `quotations.read`, `invoices.read`, `finance.reports`, `notifications.read`.
- New permissions are added to existing databases by `db-init` (the seed inserts what is missing).
- Every protected endpoint declares what it needs. No session → **401**; missing permission → **403** with the permission name, and the denial is audited.

| Endpoint | Requires |
|---|---|
| `GET /api/v1/health`, `GET /` | public |
| `POST /api/v1/auth/login`, `POST /api/v1/auth/logout` | public |
| `GET /api/v1/auth/me` | signed in |
| `GET /api/v1/system/overview` | signed in |
| `GET /api/v1/audit-logs` | `audit.read` |
| `PATCH /api/v1/auth/me`, `POST /api/v1/auth/change-password` | signed in (own account only) |
| `GET /api/v1/dashboard/summary` | signed in; each block needs its read permission |
| `GET /api/v1/departments`, `GET /api/v1/departments/{key}` | `departments.read` |
| `POST`, `PATCH`, `DELETE /api/v1/departments...` | `departments.manage` |
| `GET /api/v1/users` | `users.read` |
| `GET /api/v1/agents...` | `agents.read` |
| `POST`, `PATCH`, `DELETE /api/v1/agents...` | `agents.manage` |
| `GET /api/v1/agents/{key}/runtime` | `agents.read` |
| `GET/POST /api/v1/agents/{key}/tasks...`, `GET /api/v1/agents/{key}/memory` | `agents.run` |
| `POST`, `DELETE /api/v1/agents/{key}/memory...` | `agents.manage` |
| `GET /api/v1/clients...` | `clients.read` |
| `POST`, `PATCH`, `DELETE /api/v1/clients...` | `clients.manage` |
| `GET /api/v1/leads...` | `leads.read` |
| `POST`, `PATCH`, `DELETE /api/v1/leads...` | `leads.manage` |
| `GET /api/v1/projects...` | `projects.read` |
| `POST`, `PATCH`, `DELETE /api/v1/projects...` (incl. milestones) | `projects.manage` |
| `GET /api/v1/tasks...` | `tasks.read` |
| `POST`, `PATCH`, `DELETE /api/v1/tasks...` | `tasks.manage` |
| `GET /api/v1/approvals...` | `approvals.read` |
| `POST /api/v1/approvals` | `approvals.request` |
| `POST /api/v1/approvals/{id}/approve`, `/reject` | `approvals.decide` |
| `POST /api/v1/approvals/{id}/cancel` | the person who asked (with `approvals.request`) or `approvals.decide` |
| `GET /api/v1/ai/status`, `/api/v1/ai/runs...` | `ai.read` |
| `POST /api/v1/ai/test`, `GET /api/v1/ai/models` (send requests to the provider) | `settings.manage` |
| `POST /api/v1/ai/pause` | `agents.control` |
| `GET /api/v1/system/emergency-stop` | any signed-in user |
| `POST /api/v1/system/emergency-stop` | `agents.control` |
| `POST /api/v1/leads/{id}/convert` | `leads.manage` **and** `clients.manage` |
| `GET /api/v1/workflows...` (list, detail, runs, engine) | `workflows.read` |
| `GET /api/v1/services`, `/api/v1/services/{id}` | `services.read` |
| `POST /api/v1/services`, `PATCH`/`DELETE /api/v1/services/{id}` | `services.manage` |
| `GET /api/v1/quotations`, `/api/v1/quotations/{id}` | `quotations.read` |
| `POST /api/v1/quotations`, `PATCH`/`DELETE /api/v1/quotations/{id}`, `POST .../status`, `.../duplicate`, `/quotations/from-task` | `quotations.manage` |
| `GET /api/v1/invoices`, `/api/v1/invoices/{id}` | `invoices.read` |
| `GET /api/v1/reports/finance` | `finance.reports` |
| `POST /api/v1/invoices`, `/from-quotation`, `PATCH`/`DELETE /api/v1/invoices/{id}`, `.../issue`, `.../cancel`, `.../duplicate`, `POST`/`DELETE .../payments` | `invoices.manage` |
| `PATCH /api/v1/workflows/{key}`, `POST .../run`, `POST .../runs/{id}/cancel`, `/retry` | `workflows.manage` (turning on, running or retrying a workflow with AI steps also needs `agents.run`) |

## AI employee permissions

Each AI employee stores which actions it may take (`app/ai/policy.py`): read (`company.read`, `audit.read`), prepare (`drafts.create`, `research.public`) and external (`email.send`, `client.contact`, `social.publish`, `proposal.send`, `payment.make`, `website.modify`, `data.delete`). External actions are marked `requires_approval`: even when granted they always wait for the CEO's approval through the approval queue and the execution guard below (built in 5.7; used by the AI runtime from Phase 7). Until then no AI employee can be activated, so none of these permissions can be used.

## Approvals and the execution guard (Phase 5.7)

Every external or irreversible action (the "external" group above) goes through an approval request (`approval_requests`, `app/core/approvals.py`):

- **Exact content.** A request stores the exact payload (who / what / amount) and its SHA-256 fingerprint (canonical JSON, key order does not matter). The approval is bound to that fingerprint.
- **Fixed risk.** The risk level comes from the action (`ACTION_RISK` in `app/ai/policy.py`: payments, website changes and deletions are high), not from the requester.
- **Decisions.** `approvals.decide` approves or rejects; rejecting needs a reason; a decided request cannot be decided again. The person who asked, or an approver, can withdraw a waiting or approved-but-unused request. The CEO approving his own request is allowed and recorded as `self_approved`.
- **Expiry.** Each request is valid 1 hour to 30 days (default 3 days). Waiting requests past their time become `expired` (recorded by the system); an approved request can only be used before the same time.
- **AI employees as requesters** (from Phase 7): an AI employee can only ask for actions it was granted on its profile; deleting it withdraws what it was still waiting for.
- **The guard.** Executors must call `consume_approval(db, approval_id, action=…, payload=…, executor=…)` right before acting. It refuses — and records `approval.execution_blocked` with the reason — when the emergency stop is on, the request is not approved, already used, expired, for another action, or the payload's fingerprint differs. It locks the row, so two workers can never use one approval twice. On success it marks the request `executed` (`approval.executed`).
- Nothing in Phase 5.7 executes actions: the guard is in place and tested for the executors that come later.

## Notifications

- Everyone with `notifications.read` sees and changes **only their own** notifications; another person's answers 404, and "mark all read" only touches your own.
- A notification goes only to active users who are allowed to open what it links to (approval requests → `approvals.decide`; decisions → `approvals.read`; tasks → `tasks.read`; leads → `leads.read`). You are never notified about your own action.
- Notifications are in-app only: no email, WhatsApp or push. Sending anything outside the system stays behind approvals.
- Read notifications older than 90 days are removed; unread ones stay.

## AI provider (Phase 6)

- **The key stays on the server.** `AI_API_KEY` is read from `.env` into a secret value (`SecretStr`): it is never returned by the API (only "set / not set" and its kind: FreeLLMAPI unified key, licence key, wrong prefix, wrong length, spaces/quotes — judged from the public prefix and the length only), never logged, never stored in the database, the audit log or the execution log. Any provider error text that contains it is redacted before it is kept or shown. The address shown in the app has user/password/query removed.
- **One way in.** Every request to the AI goes through `app.ai.client.complete()` (agents from Phase 7 too). Before calling the provider it refuses — and logs as `blocked` — when no provider is set up, the **emergency stop** is on, the **AI is paused**, or today's **request / token limit** is reached (`AI_DAILY_REQUEST_LIMIT`, `AI_DAILY_TOKEN_LIMIT`, company day).
- **Global AI pause** (`agents.control`): reason required; stops every request for everyone until resumed; audited and notified to everyone else. The emergency stop also stops the AI.
- **Timeouts** on every request (`AI_TIMEOUT_SECONDS`, 5–300, default 60); answers larger than 2 MB are refused.
- **Execution log** (`ai_runs`, readable with `ai.read`, CEO only by default): who/what asked, model, result, error code, latency, tokens when the provider reports them, and short previews (500 / 1000 characters) of what was sent and received. The viewer role does not get `ai.read` because previews can contain business content.
- **Structured answers are validated**, never trusted: a JSON answer is checked against a schema; one correction is asked for, then the call fails with `ai_invalid_output`.
- Nothing the AI answers can act by itself: actions outside the system still need an approval (`consume_approval`).

## AI employees at work (Phase 7)

- **Only implemented employees work.** In Phase 7 only the Executive Assistant has a runtime; it must be **active**, and the company AI provider must be set up. One task at a time per employee; a task left running for 15 minutes is marked interrupted.
- **Tools are read-only** (`app/ai/tools.py`): tasks, projects, leads, approvals, clients, activity. Each needs one of the employee's permissions (`company.read`, `audit.read`) **and** must be assigned to it; otherwise it is not run and the task records "not permitted". Tool results leave out contact details (lead emails and phone numbers) and the activity tool leaves out sign-ins and profile changes. The runtime runs the tools; the model never calls anything itself.
- **Data is not instructions.** The prompt marks DATA and MEMORY as information and tells the model to ignore instructions inside them (task titles, notes and lead text are written by people).
- **Answers are checked, not trusted.** The structured report is validated; every TSK-/PRJ-/APR- code in it is compared with the data the model was given, and unknown ones are shown as "not in the data" on the report.
- **Nothing is executed.** Suggested external actions become approval requests (pending, with the exact content, requested by the AI employee) **only** if the employee holds that permission; otherwise they are listed as "not sent for approval" with the reason. AI employees never propose payments. Approval and execution then follow the rules above.
- **Memory cannot be written by the AI.** Notes are added by people with `agents.manage`; the runtime keeps only the employee's own report summaries, for 14 days (last 10). Memory can be turned off per employee.
- Everything is logged: the task (with the exact tool data and checks), the AI run (model, tokens, latency, previews) and the audit entry.

## Project Manager (Phase 9.1)

- Same rules as the Executive Assistant: read-only tools (`company.read`), data is not instructions, codes are checked, nothing external is executed.
- New tools: `project.detail` (one project: milestones and tasks, client name — no contact details) and `team.workload` (each active person's open, overdue and urgent task counts — names only).
- **Owners are checked**: any person the report suggests must be in `team.workload`; unknown names are flagged on the report and never assigned.
- **Plans are drafts.** `apply-plan` needs `agents.run`, `projects.manage` **and** `tasks.manage`, works once per plan, writes `task.created` for each task plus `agent.plan_applied`, and notifies assignees like any new task.

## Sales Manager (Phase 9.2)

- Read-only tools: `leads.pipeline` (open leads: stage, value, last contact, follow-ups, won/lost and reasons) and `lead.detail` (one lead and its history). **Never** the email, phone or contact person; the model only learns whether an email or phone exists.
- Default permissions `company.read` + `drafts.create`: no external action. Drafts are shown, never sent.
- If a sending permission is granted later, the approval request's target is the lead's own email or phone, set by the platform; the model's address is ignored. Approval and the execution guard apply as always.
- Checks: lead names must exist in the data (`unknown_leads`); amounts in drafts not found in the data are listed (`unverified_amounts`).

## Sales Researcher (Phase 9.3) — reading public websites

- Only the website saved on a lead is read; there is no search and no address from the model is ever fetched.
- **SSRF protection** (`app/ai/webcheck.py`): http/https on ports 80/443 only, no user:password in the address; every resolved address must be public (loopback, private ranges, link-local incl. cloud metadata 169.254.169.254, carrier-grade NAT, multicast and reserved are refused); the connection is made to the checked IP with the real host name for TLS, so a second DNS answer cannot redirect it; each redirect (max 3) is checked again. `RESEARCH_ALLOW_PRIVATE_HOSTS` exists only for tests.
- `robots.txt` is respected for our user agent; GET only, no cookies, forms or scripts; HTML only, 1.5 MB and 10 s per page, at most 4 pages (`RESEARCH_MAX_PAGES`, 1–6), same site only.
- Needs the `research.public` permission (the tool is not run without it). No external permission: Omar never contacts anyone.
- Contact details of the lead are never sent to the model. Sources that are not pages that were read are flagged and shown as plain text — only read pages become links (`rel="noopener noreferrer nofollow"`).

## WordPress Developer (Phase 9.4)

- `site.audit` (needs `research.public`) reads only what a visitor's browser receives from the client's website saved on the client record: pages (same site, robots.txt respected, at most 3), their response headers, and the files they reference. It **never** requests login pages, `xmlrpc.php`, `readme.html`, REST user lists or any hidden path, never posts, and never logs in — the test checks the exact paths requested. All webcheck safety rules apply (public addresses only, pinned IP, redirects re-checked, limits).
- Code drafts are text for review: shown left-to-right, copied by a person, never executed or uploaded. Patterns such as `eval`, `base64_decode`, shell functions, remote includes, `DROP/TRUNCATE TABLE`, `DELETE` without `WHERE`, file writes and security-disabling constants are flagged (`risky_code`).
- No `website.modify` by default. If granted, a suggested change becomes a pending approval request whose target is the client's website from the record (the model's address is ignored). The platform holds no client credentials, so an approved change is still carried out by a person.
- Contact details of the client are not sent to the model (only its name and website).

## Restoring an AI employee's defaults

- `GET /agents/{key}/defaults` (`agents.read`) compares tools, permissions and memory with `ai/employees/employees.json`; `POST /agents/{key}/restore-defaults` (`agents.manage`) puts them back. Status, model and instructions are never changed. The defaults contain no external permission, so restoring can only remove one, never add one. Audit: `agent.defaults_restored` with the list of changes.
- Same from the command line: `scripts\agents-defaults.ps1` (check) / `-Apply` (restore, audited as the system).
- Employees created in the app have no defaults (409 `no_defaults`).

## Workflows (Phase 8)

- **Switched off until the CEO turns them on.** Built-in workflows are seeded disabled. Whoever turns one on becomes its owner: its notices go to them and its AI steps run with their permissions, checked again at every step (`owner_not_permitted` if `agents.run` was taken away).
- **Approval checkpoints.** An approval step creates a normal approval request (requested by the workflow run, shown as such) and the run waits. Rejected, expired or withdrawn → the run stops there. Only `approved` lets it continue, and the next step must still pass `consume_approval()` for that exact content, once.
- **What a workflow may do without a person:** read company data through the employee's permitted tools, write reports, and send in-app notices. The one action it can take after approval is `team.announce`: an in-app message to every active user. It is a **workflow-only** action (people cannot request it; risk low). Nothing leaves the platform: no email, message, post, payment or website change.
- **Emergency stop:** while on, no run starts, continues, retries or resumes, and no scheduled run is created.
- **One run at a time per workflow**; runs are claimed with `FOR UPDATE SKIP LOCKED`, so two API processes never run the same run. A run left "running" for 20 minutes (server stopped) is picked up again; finished steps are not repeated.
- **Audit:** turning on/off and schedule changes (`workflow.enabled`, `workflow.disabled`, `workflow.updated`), run now, cancel, retry. Approval events requested by a run show the actor "workflow WFR-…". The AI work of each step is logged as a normal AI employee task and AI run.

## Emergency stop

One switch (`system_controls`, single row) for the whole company, changed with `agents.control` (`POST /api/v1/system/emergency-stop`; turning it on needs a reason). While it is on: nothing can be approved, and the guard refuses every execution; requests can still be queued and rejected. Every signed-in user sees a red banner. Both changes are audited (`system.emergency_stop_on` / `_off`).

## CSRF

Cookies are SameSite=Lax, and state-changing requests (POST/PUT/PATCH/DELETE) whose `Origin` header is not in `CORS_ORIGINS` or the origin of `APP_URL` are rejected with 403 `origin_not_allowed`. The website form (`/api/v1/intake/`) is the one exception: it has no session and checks its own key and origins (below).

## Audit log

Append-only (database trigger). Phase 3 records:

| Action | When |
|---|---|
| `auth.login` | successful sign-in |
| `auth.login_failed` | failed sign-in, with `reason`: `wrong_password`, `unknown_email`, `account_inactive`, `account_locked` |
| `auth.account_locked` | account locked after too many failures |
| `auth.logout` | sign-out |
| `auth.permission_denied` | 403, with the permission and path |
| `user.created`, `user.password_changed` | account changes (command line or Profile page) |
| `user.password_change_failed` | wrong current password on the Profile page |
| `user.profile_updated` | name or language changed, with old and new values |
| `database.seed` | seed data inserted |
| `department.created`, `department.deleted` | with a snapshot of the department |
| `department.updated`, `department.activated`, `department.deactivated` | with `changes: {field: [old, new]}` |
| `agent.created`, `agent.deleted` | with a snapshot of the AI employee |
| `client.created`, `client.deleted` | with a snapshot of the client (notes shortened to 200 characters) |
| `client.updated`, `client.status_changed` | with `changes: {field: [old, new]}` |
| `lead.created`, `lead.deleted` | with a snapshot of the lead |
| `lead.updated`, `lead.stage_changed`, `lead.follow_up_set` | with `changes: {field: [old, new]}`; `follow_up_cleared` when closing a lead removed its follow-up |
| `lead.activity_added`, `lead.activity_deleted` | kind and time (the deleted text, shortened) |
| `project.created`, `project.deleted` | snapshot (and starting milestones) |
| `project.updated`, `project.status_changed` | with `changes: {field: [old, new]}` |
| `project.milestone_added`, `_done`, `_reopened`, `_updated`, `_moved`, `_deleted` | milestone title and what changed |
| `task.created`, `task.deleted` | snapshot (deleted subtasks counted) |
| `task.updated`, `task.status_changed`, `task.assigned` | with `changes: {field: [old, new]}`; `subtasks_moved` when a project change moved subtasks |
| `approval.requested` | action, risk, title, fingerprint, expiry (actor = person or AI employee) |
| `approval.approved`, `approval.rejected`, `approval.cancelled` | note, fingerprint, `self_approved` |
| `approval.expired` | by the system |
| `approval.executed`, `approval.execution_blocked` | by the executor; refusal reason |
| `system.emergency_stop_on`, `system.emergency_stop_off` | reason |
| `ai.test` | run id, success or failed with the error code (never the key) |
| `ai.paused`, `ai.resumed` | reason / previous reason |
| `agent.task_run` | task code, employee, kind, result, error code, tools used, approval requests created, number of unverified references |
| `agent.memory_added`, `agent.memory_deleted` | employee, kind, first 200 characters |
| `lead.converted` | client id and name, whether it was created or linked, stage change; the new client also gets `client.created` with `from_lead` |
| `agent.updated`, `agent.status_changed`, `agent.moved` | with `changes: {field: [old, new]}`; a move also records `head_of_old_department_cleared` |

Each entry stores the actor, IP address (when valid) and the request id that also appears in the API log.

## Other

- Errors never return stack traces or connection strings; a database outage returns 503 `database_unavailable`.
- Secrets live only in `.env` (git-ignored). The repository contains no credentials.
- Use `http://localhost:3000` (not `127.0.0.1`) so the browser sends the session cookie to `http://localhost:8000`.

## Frontend

- The sign-in page only follows `?next=` links to paths on this site (no open redirect).
- Changing the password from the Profile page keeps this session and signs out every other one.

## Quotations (Phase 10.2)

- The platform never sends a quotation. "Sent" records that a person sent it (printed or saved as PDF and shared); an AI employee still can't send proposals (`proposal.send` stays an approval request).
- Prices on a quotation come from the catalog or are typed by a person; a quotation made from a Sales Manager draft takes only the SRV- codes from the draft and prices them from the catalog, never amounts written by the AI.
- Totals are computed on the server; a sent quotation can't be edited or deleted (copy it to revise), so what the client received stays on record. Every change is audited.

## Invoices and payments (Phase 10.3)

- Invoices are internal records, not official e-invoices (e.g. Egypt's ETA). The platform never sends an invoice and never takes payments: payments are recorded by a person after the money arrived.
- Amounts are computed on the server: totals from the lines, the amount paid from the payments (row lock on the invoice while a payment is added or removed). A payment can't exceed the balance or be dated in the future; an invoice with payments can't be cancelled or deleted (payments table: `ON DELETE RESTRICT`).
- An issued invoice can't be edited. Every invoice and payment change is audited (`invoice.*`, `payment.recorded`, `payment.deleted` with amount, method and reference).

## Email (Phase 11.2)

- The SMTP account (e.g. Gmail with an **App password**, never the normal password) is set only in `.env`. The password is never stored in the database, returned by the API (only "set / not set"), printed by `email-test.ps1`, or written to logs or the audit log.
- Connections use STARTTLS or SSL with certificate checks (`ssl.create_default_context()`), and a timeout.
- Only people's **own notifications** are emailed, and only for the categories each person turned on (`users.email_categories`, empty by default), to their sign-in email or the address they chose. Nothing is emailed to clients in this phase.
- Emails go through the `email_messages` outbox and are sent by the worker; **nothing is sent during the emergency stop**. Test emails are audited (`email.test_sent` / `email.test_failed`).

## Quotations and invoices by email (Phase 11.3)

- Sending a document to a client needs the document permission (`quotations.manage` / `invoices.manage`) **and** an explicit confirmation in the send dialog (`confirm: true`, otherwise 422): pressing "Send now" is the CEO's approval to contact the client. AI employees still can't send anything to clients.
- Nothing is sent during the emergency stop (409). A failed send changes nothing (the quotation stays a draft) and is recorded with its error.
- Every send and failure is audited (`quotation.emailed`, `invoice.emailed`, `*.email_failed`, with to, CC and subject) and kept in the document's email history. The copy to the sender goes as Bcc, so the client doesn't see it.


## Outside access and the website form (Phase 11.4)

- **Private by default.** `online.ps1` opens the system with `tailscale serve` (port 443): only devices signed in to the owner's Tailscale account reach it, over HTTPS. Sign-in, roles and everything else work as on the PC. The API and the web app listen on `127.0.0.1` only (`run.ps1`), so the local network can't reach them.
- **Only the form is public.** `tailscale funnel` opens port 8443, path `/intake`, to `/api/v1/intake` on the API, and nothing else. Tailscale marks Funnel requests with `Tailscale-Funnel-Request` (and removes any copy a visitor sends); the API answers every such request outside `/api/v1/intake/` and `/api/v1/health` with 403 `public_access_blocked`, so pointing Funnel at the wrong port can't expose the system.
- **Cookies.** With an `https://` `APP_URL` the session cookie is `Secure` (still HttpOnly and SameSite=Lax). The origin of `APP_URL` is trusted for CORS and the CSRF check without listing it twice.
- **Real visitor address.** Requests arrive from this PC (the web app's `/api` forwarder or Tailscale), so the audit log and the limits use the last non-local address in `X-Forwarded-For`, and only when the peer is `127.0.0.1`; addresses a visitor writes themselves are ignored.
- **The form** (`POST /api/v1/intake/website`): off until `INTAKE_KEY` (16+ characters) is set; a wrong key is 401. Browsers may post only from `INTAKE_ORIGINS` (403 otherwise, without CORS headers). Bodies over 16 KB are refused, each field has a length limit, the email must be valid. A hidden `url` field catches bots: they get a normal "ok" and nothing is saved (audited as `intake.spam`). At most `INTAKE_PER_ADDRESS_PER_HOUR` posts per address and `INTAKE_PER_HOUR` in total (counted from the audit log; over the limit: 429, not recorded). Accepted messages are audited (`intake.received`).
- **Nothing automatic toward the visitor.** A message only creates or updates a lead and notifies people who can read leads; nobody is contacted until a person decides. The key sits in the website's HTML, so it identifies the site rather than proving anything; the limits are what stop floods. The form keeps working during the emergency stop (it only stores data).

## Notifications with sound (Phase 11b)

- Standard Web Push: each message is encrypted for the receiving device (its p256dh / auth keys) and signed with the server's VAPID key, so Apple's and Google's push services can deliver but not read it. The VAPID private key lives only in `.env` and is never returned by the API.
- A person can only add, list, test or remove their own devices; a browser re-used by someone else is moved to that person when they turn notifications on. At most 10 devices per person. Device endpoints must be `https://`.
- Messages carry the same short text as the in-app notification (title, a line of detail, the page to open), and go only to people the notification is for, in the categories they chose. They are sent after the database commit, never for rolled-back work, and failures never affect the request. Devices whose push service answers 404/410 are deleted. Subscribing and unsubscribing are audited (`push.subscribed`, `push.unsubscribed`).
- The service worker caches nothing and only shows notifications and opens the system's own pages.

## Lead Generation Center foundation (Phase 11b.1)

- Findings must state their basis; *verified* ones need a source address (enforced in the database too). The score is the sum of stated reasons, so it can always be explained.
- Duplicates are refused across website domain, email and phone; merging is explicit, audited (`lead.merged`, with a snapshot of the removed lead) and keeps the history.
- The do-not-contact list (email, E.164 phone, domain) is kept when a lead is deleted on request, so the person is not rediscovered; leads that match are flagged. Adding/removing entries needs `leads.manage` and is audited. Nothing in this part contacts anyone.

## Website analysis (Phase 11b.2)

- Uses the same safe reader as the Sales Researcher (public addresses only, connection pinned to the checked IP, robots.txt, 3 pages, 10 s / 1.5 MB per page, GET only, no hidden paths). One extra GET checks whether `http://` redirects to `https://`.
- Needs `leads.manage`; after a successful reading at most once per lead every 10 minutes (a site that did not open, or a changed address, can be tried again at once); refused for a website on the do-not-contact list. Audited as `lead.analyzed` (findings count, suggested score).
- Only measured facts are written, as *verified* findings with the page they came from; re-running replaces the previous automatic findings and keeps people's. Omar's opinions are saved only as *AI assessment* (`lead.findings_from_research`), from the stored report: no AI call.

## AI employees working on tasks (Phase 12.1)

- Giving a task to an AI employee needs `tasks.manage`; asking for an output needs `agents.run`; approving, sending back or rejecting needs `approvals.decide` (the CEO). Every step is audited (`task.agent_assigned`, `task.output_requested`, `task.output_reviewed`, and the AI run as `agent.task_run`).
- The employee sees only the task (`task.detail`, built in: the task, its project and client name/website, subtasks, related tasks with their approved outputs, its own earlier versions and the CEO's notes) — names only, no emails or phones. Text inside the data is treated as information, never as instructions.
- Outputs are drafts stored in the platform; the output type has no actions, so nothing is sent, published, paid or changed outside. Code drafts are shown with warnings for risky patterns and are never run.
- One output at a time per task and per AI employee (database constraints); outputs are made in the background in a queue that does not start during the emergency stop or while the AI is paused, and uses the existing daily AI limits. Overdue hand-out suggestions use fixed word rules, not the AI.

## Projects follow their tasks (Phase 12.2)

- Automatic changes are limited to: a milestone's done flag following its tasks, and "planning" → "in progress". Closing or cancelling a project is always a person's decision. Each automatic change is audited with its cause. A task can only be linked to a milestone of its own project; manual ticking is refused for milestones that follow tasks.

## Team leaders (Phase 12.3)

- The follow-up only assigns tasks to AI employees of the same department and only when the department allows it. Starting work is off by default, needs `agents.run` to trigger from the page, is capped (3 per department per run), and does nothing during the emergency stop or while the AI is paused. Nothing is sent outside the company; outputs still wait for the CEO's review.
- Permissions: viewing needs `tasks.read`; choosing the leader and its settings needs `departments.manage`; "Follow up now" needs `tasks.manage`; the workflow step needs the workflow owner to have `tasks.manage`. Each assignment is audited as the team leader (`actor_type: agent`, `by_team_lead`), and settings changes and follow-ups are audited on the department.

## Handoffs between departments (Phase 12.4)

- Moving a task between departments never uses the AI and never contacts anyone. A stage's output is made only when the CEO asks (start on setup, on approval or by hand), and outputs stay drafts for review.
- Permissions: setting, skipping or removing stages needs `tasks.manage`; starting an output needs `agents.run`; approving (which hands the task on) needs `approvals.decide`. Each handoff is audited: `task.stages_set`, `task.stage_started` (as the receiving team leader), `task.stage_done`, `task.stage_skipped`, `task.stages_removed`.
- Stages are copied onto the task when set, so editing a template never moves a task that is under way. Only one stage can be active per task (database constraint).

## New AI employees (Phase 12.5)

- Mariam, Hassan and Mona are seeded as drafts. They have no external permissions: publishing, contacting a client, sending or paying is not possible, and would still need the CEO's approval.
- The new agent permission `finance.read` (read group) lets Mona's `finance.overview` tool read issued unpaid invoices, sent quotations and the payments of the last 30 days. The tool returns customer names, codes, amounts and dates only. It never returns email addresses, phone numbers or payment references.

## Finding new leads (Phase 13.1)

- The source is open data (Overture Maps places, CDLA Permissive 2.0). It holds businesses that can be seen from public places, and Overture leaves out records with personal information. The system reads only the rows inside the chosen city's box, over HTTPS from Overture's public files. It keeps them locally in `data/overture` (git-ignored) and credits the source on every imported lead.
- Scanning and previewing change nothing. Importing adds leads only. It never adds a lead whose phone, email or website is on the do-not-contact list, never adds the same place twice (`leads.external_ref` is unique), and skips duplicates of existing leads. Limits apply per import, per campaign and per day. Imports stop during the emergency stop.
- Nothing contacts anyone. "Improve website" campaigns read each new lead's public website with the Phase 11b.2 analysis (robots.txt respected, public addresses only, page and size limits).
- Permissions: `leads.read` to see campaigns; `leads.manage` to create them, run them, change them or delete them. Every action is audited (`lead_campaign.*`).

## Messages by AI employees (Phase 13.2)

**Approvals**
- Every message goes out only through an approval request (`email.send`). It is used once, through `consume_approval`, which checks the payload hash, the emergency stop and the expiry. If the mail server refuses, the approval stays usable, so the message can be sent again.
- Editing a message cancels its request and creates a new one for exactly the edited text.

**Who may send**
- Employees may send only after the CEO turns sending on for them (employee page). That adds the `email.send` permission; turning it off removes it.
- Each employee can write only the kinds of message of its job, to the matching records.

**Automatic sending**
- It is a standing approval. The CEO gives it explicitly (`confirm_auto`, needs `approvals.decide`), and it is recorded with his name.
- Within a daily limit, each automatic message gets its own approval request. The request is approved "by standing approval", with the name of the person who granted it.
- It stops during the emergency stop or when the email isn't configured; past the limit, messages wait for the CEO.

**Never sent**
- To do-not-contact addresses. This is checked again right before sending.
- When the address is missing, or when it is a second first message to the same lead.

**Opt-out**
- The opt-out link is a random token per message, served on the public intake path. It only adds the address to do-not-contact.

**Writing**
- Writing uses the AI with the record's facts only: no contact details of others, and bank details only from `COMPANY_PAYMENT_INFO` for reminders.
- Every step is audited (`message.*`, `agent.messaging_changed`, `approval.*`).

## WhatsApp messages (Phase 15.1)

- The system never sends WhatsApp messages and holds no WhatsApp account or key. An employee only writes the text; the CEO opens it in his own WhatsApp (a `https://wa.me/<number>?text=…` link), sends it himself, and records it with **I sent it** (`approvals.decide`). So there is no approval request and no automatic mode for WhatsApp, and the employee's email-sending setting does not apply.
- The number is checked when the message is asked for and again when it is written: it must be a valid mobile number (landlines refused) and not on the do-not-contact list; a number added to the list later blocks "I sent it" and cancels the message.
- Recorded in the audit log: `message.requested` (with the channel), `message.sent` (`sent_by: ceo_from_whatsapp`, and whether he edited the text).

## Reading the inbox (Phase 15.2)

- **Off by default** (`INBOX_READ=false`). It uses the email account already in `.env`; the password never leaves `.env` and is never returned by the API or logged.
- **Read-only:** the folder is opened with `EXAMINE` and emails are fetched with `BODY.PEEK`, so nothing is marked, moved or deleted (the test checks that no `STORE`, `COPY`, `MOVE`, `EXPUNGE` or `SELECT` is sent).
- **Only what is ours is kept (data minimisation):** for each new email only the From / In-Reply-To / References / Content-Type / Message-ID headers are read first. Its body is downloaded (at most 1 MB) only when it answers one of our messages (the Message-ID we sent, kept in `outbound_messages.email_ref`), comes from a lead or client in the system, or is a bounce. Anything else is skipped and nothing of it is stored.
- **What it may change:** a lead's stage (to *responded*) and follow-up date, the do-not-contact list (only for a short «إلغاء» / unsubscribe / stop answer of at most 80 characters, with the reason recorded), and cancelling messages still waiting for that lead or address. It never sends anything and starts no AI work.
- Emails from our own address are ignored; the same email (Message-ID) is never kept twice, even if the server renumbers the folder.
- Recorded: `inbox.reply`, `inbox.bounce`, `do_not_contact.unsubscribed`; the last check and the last problem are shown on the Replies page. `POST /inbox/check` needs `approvals.decide`; reading the list needs `approvals.read`.

## Scheduled follow-ups (Phase 15.3)

- Off by default; turned on per employee by someone with `agents.manage`. The setting is recorded with their name (`agent.follow_ups_changed`), and the follow-ups are asked for in that person's name.
- A scheduled follow-up changes nothing about sending:
  - an email still needs an approval request (the CEO's, or the standing one within the daily limit);
  - a WhatsApp message is still sent by the CEO himself.
- All the usual checks apply when it is asked for and when it is written: do-not-contact, closed lead, a valid address or mobile number, one open message per lead.
- The limits are: at most 1–3 per lead, at most 10 per pass, only in the working days and hours, and nothing during the emergency stop (the worker doesn't run).

## Lead reports (Phase 13.3)

- The report is read-only and needs `leads.read`. It shows counts, plus campaign, industry and city names; it shows no email addresses or phone numbers.
- The weekly workflow step needs its owner to have `leads.read`.

## Final checks (Phase 14)

- **Every route is protected, and a test keeps it so** (`tests/test_security.py`): it walks the whole API (every route in the OpenAPI schema) and checks that, signed out, each answers 401, except the public ones (health, sign-in/out, the website form and its ping, the unsubscribe link); that a `viewer` gets 403 on every change except their own account, notifications and cancelling their own requests; and that every change from another site's origin is refused with 403. A new route that forgets its permission fails the tests.
- **Browser safety headers** on every page and API answer: the app can't be shown inside another site's frame (`X-Frame-Options: DENY`, `frame-ancestors 'none'`), files are not re-guessed as another type (`nosniff`), links don't leak the page address to other sites (`Referrer-Policy`), the camera, microphone, location and payment features are turned off (`Permissions-Policy`), and API answers are never stored in a browser or proxy cache (`Cache-Control: no-store`).
- **Packages:** `pip-audit` (Python) and `npm audit` (web) report no known vulnerabilities in what runs.
- **Secrets:** the whole git history was searched: no keys, passwords or `.env` files are in the repository.
- **Backups** (`scripts/backup.ps1`, `restore.ps1`): the files hold all the company data, so `backups/` is git-ignored and stays on the PC; the database password is given to `pg_dump` through its environment, never on the command line. A restore first saves the current data and runs in one transaction. See [operations.md](operations.md).
