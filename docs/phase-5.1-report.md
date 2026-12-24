# Phase 5.1 report — Departments

Date: 2026-12-24 · Branch: `phase-5/departments`

## Objective

Manage the company's departments for real: list, search, create, edit, assign a manager and a lead AI employee, activate/deactivate, delete safely — with permissions, validation, error handling and a full change history.

## Implemented

Database — migration `0003`:
- `departments.manager_user_id` → users (SET NULL), `departments.head_agent_id` → agents (SET NULL).
- Unique English name (case-insensitive) and unique Arabic name.

API (`app/api/v1/departments.py`, `users.py`):
- `GET /departments` (search, inactive filter), `GET /departments/{key}` (with its AI employees) — `departments.read`.
- `POST`, `PATCH`, `DELETE /departments…` — `departments.manage`.
- Key generated from the English name if empty (a number is added when taken); key cannot be changed.
- Checks: names required and unique; key format; manager must be an active user; lead AI employee must belong to the department; a department with AI employees cannot be deleted (409, "deactivate instead").
- Audit: `department.created` / `deleted` (snapshot), `updated` / `activated` / `deactivated` (old → new values). No entry when nothing changed.
- `GET /users` (read-only list for choosing a manager, `users.read`); audit log filter by `entity_type` / `entity_id`.

Interface:
- Sidebar "Departments" (with `departments.read`); dashboard department names link to their page.
- List: search (Arabic or English), show/hide inactive, manager, lead AI employee, AI-employee count, status.
- Detail: description, manager, lead, key, dates, AI employees, history of changes (with `audit.read`).
- Create / edit dialog, deactivate with confirmation, activate, delete with confirmation; errors shown in Arabic/English next to the field.
- Read-only for roles without `departments.manage` (no buttons, "Read only" label; the API also refuses).
- Reusable `Dialog` and `ConfirmDialog` components.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 90 tests (26 new for departments) | PASS 90/90 |
| 2 | List order, search in Arabic and English, detail with AI employees, unknown key → 404 | PASS |
| 3 | Create: generated key, trimmed names, next order, audit snapshot | PASS |
| 4 | Create validation (9 cases): empty/blank names, bad key, taken key, duplicate English (case-insensitive) and Arabic names, negative order, unknown manager, name that gives no valid key | PASS |
| 5 | Update: description, manager, lead AI employee; clear with null; audit lists exactly the changed fields; no change → no audit entry | PASS |
| 6 | Lead AI employee from another department → 422; inactive user as manager → 422; null name → 422; duplicate name → 409; key cannot be changed | PASS |
| 7 | Deactivate/activate: audited, hidden from the active list, shown as inactive on the dashboard | PASS |
| 8 | Delete: with AI employees → 409; empty department → deleted, audit snapshot kept | PASS |
| 9 | Permissions: viewer reads but gets 403 on create/update/delete; anonymous → 401; foreign Origin → 403 | PASS |
| 10 | Migration: models match migrations; upgrade of the real Phase 4 database 0002 → 0003 kept all data | PASS |
| 11 | ESLint, `tsc`, `next build` (detail page: Partial Prerender) | PASS |
| 12 | Browser (Arabic): list 7, search; create with duplicate name → Arabic error; create → detail + history; deactivate → activate; delete → back to list; edit Sales manager + lead (only Sales AI employees offered); delete Sales refused with explanation | PASS |
| 13 | Browser: English detail; unknown department message; mobile 390 px Arabic and English, list and detail — no horizontal overflow | PASS |
| 14 | Browser as viewer: no edit buttons, no history card, "Read only" label; API PATCH → 403; no console errors | PASS |
| 15 | CEO's path: database at 0002 (Phase 4) → fresh `git clone` of `phase-5/departments` into `PrimeBitWeb AI Company OS` → `setup.ps1` → `db-init.ps1` (0002 → 0003) → `test.ps1` (90 passed, "All checks passed") → deep link `/departments/sales` → sign-in → back on the Sales page | PASS |

Bugs found by the tests and fixed:
- The dashboard query broke when departments got a second link to AI employees (ambiguous join) → explicit join.
- A duplicate name created without a key reported "key already used" → names are checked first; generated keys get a number.
- Next.js build failed for `/departments/[key]` (URL hook outside Suspense) → the sign-in guard reads the path only when redirecting; the page reads its parameter inside `<Suspense>`.
- English text inside the Arabic page moved its full stop to the wrong side → free text uses automatic direction.
- A form error stayed visible after the field was corrected → cleared on edit.

## Known issues

- Department descriptions from the seed data are in English only (one description field).
- Moving AI employees between departments comes with module 5.2 (AI Employees management).
