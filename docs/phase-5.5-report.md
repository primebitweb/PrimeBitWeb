# Phase 5.5 report — Projects

Date: 2026-12-25 · Branch: `phase-5/projects`

## Objective

Run PrimeBitWeb's delivery work in the platform: projects linked to clients (or internal), with type, status, priority, dates, budget, manager, department, and milestones whose completion gives the progress — with permissions, validation and full history.

## Implemented

Database — migration `0007`:
- `projects`: readable number from a database sequence (shown `PRJ-0001`, never reused), name, client (RESTRICT; empty = internal project), type (website, online store, redesign, landing page, maintenance, custom development, SEO, other), status (planning, in progress, on hold, client review, completed, cancelled), priority (urgent, high, normal, low), description, start and due dates (due ≥ start), completion time (set exactly when completed), budget + currency, project manager, department, creator.
- `project_milestones`: ordered steps with optional due date, done + done time; deleted with the project.
- Permissions `projects.read` (CEO, viewer) and `projects.manage` (CEO), added by `db-init`.

API (`app/api/v1/projects.py`): list (search by name, client name or `PRJ-0001`; status — one, several or active; client or internal; manager; type; overdue / due in 7 days; sort by nearest deadline (closed last), priority, newest, name; paging), summary, detail, create (with optional starting milestones), update, delete; milestones add / rename / re-date / tick / move up-down / remove.
- Progress = milestones done ÷ milestones (none → no progress shown). Overdue = due date before today in the company time zone and the project still active; done milestones and closed projects are never overdue.
- Rules: unknown client / inactive manager / unknown or inactive department rejected; due before start rejected; only planning or cancelled projects can be deleted; up to 50 milestones.
- Clients: a client with projects can no longer be deleted (database RESTRICT + 409 `client_has_projects` with the count) — set it to "former".
- Audit: `project.created`, `project.updated`, `project.status_changed`, `project.deleted`, `project.milestone_added / _done / _reopened / _updated / _moved / _deleted`.
- Dashboard summary: `projects` block (active, per status, overdue, due this week, next 5 deadlines).

Interface:
- Sidebar "Projects". List with code, type, priority badge, client, status, deadline (red "Overdue"), progress bar, manager; active projects by default.
- Project page: status buttons (completing with open milestones asks first), details, milestones (tick appears immediately, add with due date, move up/down, remove with confirmation) with progress, description, history.
- New/edit dialog: client search box that asks the server (works with any number of clients) or "internal project", type/status/priority, dates (due before start blocks saving), budget (numbers only) + currency, manager, department, description, starting milestones (one per line).
- Client page: "Projects" card with status and progress, and "New project" with the client already chosen; deleting a client with projects shows the reason.
- Dashboard: "Active projects" KPI (overdue · due this week) and "Deadlines this week" card. "Projects" removed from "Coming in later phases".

Also included — the estimated-value fix from Phase 5.4 (small currency box, amount numbers only). It was pushed after PR #9 had been merged, so it had not reached `main`; it is in this branch.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 208 tests (24 new for projects) | PASS 208/208 |
| 2 | Create full project (cleaning, number PRJ-0001, client, department, manager, starting milestones, audit) and internal project (PRJ-0002); 13 invalid inputs; inactive manager and department | PASS |
| 3 | Status completed ↔ in progress sets/clears completion time; audit | PASS |
| 4 | Milestones: add at end, overdue flag, tick → progress 33 % / 67 %, done never overdue, move up/down (first stays first), rename + untick, remove (positions closed up), wrong project → 404, empty update / blank title → 422; no milestones → no progress | PASS |
| 5 | List filters (overdue, week, client, internal, type, active, several statuses), search by client name and project number, deadline and priority sorting, summary counts and next deadlines | PASS |
| 6 | Update rules (due before start, clearing start, budget, no change → no audit), delete only planning/cancelled, numbers never reused | PASS |
| 7 | Client with projects cannot be deleted (409 with count); client without projects can | PASS |
| 8 | Permissions: viewer reads only (403 on project and milestone changes); anonymous 401; dashboard block | PASS |
| 9 | Migration upgrade → downgrade → upgrade; numbering starts at 1; `schema.sql` regenerated | PASS |
| 10 | ESLint, `tsc`, `next build` (project page: Partial Prerender) | PASS |
| 11 | Browser (Arabic, Cairo time): empty state; create with client search, due-before-start blocks save, budget "60,000ج" → 60000, starting milestones; tick to 25 % / 50 %, move, add overdue milestone, remove; status; completing with open milestones asks; deleting an active project explains why; edit client → internal → back; list filters and search by client; client page projects card, client delete refused with reason, new project from client page; dashboard KPI and deadlines | PASS |
| 12 | Browser: English + dark, unknown project, cancel + delete; mobile 390 px Arabic and English (list, project page, dashboard, client page, form) — no horizontal overflow; viewer read-only, API PATCH 403; no console errors | PASS |
| 13 | CEO's path: fresh clone of `main` (Phase 5.4, database 0006) + CEO account + a client and a lead → pull `phase-5/projects` → db-init (0006 → 0007, +2 permissions, data kept) → `test.ps1` (208 passed, "All checks passed") | PASS |

Found and fixed during testing: a ticked milestone only showed its tick after the server answered (now immediate, undone if saving fails); amounts showed as "60000.00" in edit forms (now "60000").

## Known issues

- No Gantt chart or calendar view; deadlines show in the list, the project page and the dashboard.
- Projects are not yet linked to leads (e.g. "start a project from a won lead"); can be added when needed.
- Tasks inside projects come in 5.6 (Tasks and Subtasks); AI employees are not assigned to projects until they can work (Phase 7+).
