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
- `ceo`: all 20 permissions. `viewer`: `users.read`, `departments.read`, `agents.read`, `clients.read`, `leads.read`, `projects.read`, `tasks.read`, `notifications.read`.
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
| `GET /api/v1/clients...` | `clients.read` |
| `POST`, `PATCH`, `DELETE /api/v1/clients...` | `clients.manage` |
| `GET /api/v1/leads...` | `leads.read` |
| `POST`, `PATCH`, `DELETE /api/v1/leads...` | `leads.manage` |
| `GET /api/v1/projects...` | `projects.read` |
| `POST`, `PATCH`, `DELETE /api/v1/projects...` (incl. milestones) | `projects.manage` |
| `GET /api/v1/tasks...` | `tasks.read` |
| `POST`, `PATCH`, `DELETE /api/v1/tasks...` | `tasks.manage` |
| `POST /api/v1/leads/{id}/convert` | `leads.manage` **and** `clients.manage` |

## AI employee permissions

Each AI employee stores which actions it may take (`app/ai/policy.py`): read (`company.read`, `audit.read`), prepare (`drafts.create`, `research.public`) and external (`email.send`, `client.contact`, `social.publish`, `proposal.send`, `payment.make`, `website.modify`, `data.delete`). External actions are marked `requires_approval`: even when granted they will always wait for the CEO's approval — the runtime that enforces this arrives with the AI provider in Phases 6–7. Until then no AI employee can be activated, so none of these permissions can be used.

## CSRF

Cookies are SameSite=Lax, and state-changing requests (POST/PUT/PATCH/DELETE) whose `Origin` header is not in `CORS_ORIGINS` are rejected with 403 `origin_not_allowed`.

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
