# Phase 5.2 report — AI Employees management

Date: 2026-12-24 · Branch: `phase-5/agents`

## Objective

Manage the company's AI employees for real: list and filter them, open a full profile, edit profile, responsibilities and instructions, move between departments, choose what each one is allowed to do, change status — with permissions, validation and a full change history. Nothing pretends to work: an AI employee cannot be activated until an AI model is connected (Phase 6).

## Implemented

No database change (no migration). The `agents` table from Phase 2 already had every field.

Policy (`app/ai/policy.py`):
- Permission catalog for AI employees: read (`company.read`, `audit.read`), prepare (`drafts.create`, `research.public`), external (`email.send`, `client.contact`, `social.publish`, `proposal.send`, `payment.make`, `website.modify`, `data.delete`). External ones are marked `requires_approval`.
- Tool catalog is empty on purpose (tools come with their code in Phases 6–7).
- Instructions = editable role part + shared company rules (`ai/prompts/_shared-rules.md`). The shared rules are always appended by the backend and a pasted copy is dropped, so they can never be removed or duplicated. The seed uses the same function.

API (`app/api/v1/agents.py`):
- `GET /agents` (`q`, `department`, `status`), `GET /agents/catalog`, `GET /agents/{key}` — `agents.read`.
- `POST`, `PATCH`, `DELETE /agents…` — `agents.manage`.
- Create: always `draft`; key from the job title (a number is added when taken); initials from the job title if empty; responsibilities trimmed, de-duplicated, max 20 × 200 characters.
- Checks: department must exist and be active; unknown permission/tool → 422; initials 1–3 letters/digits; `active` → 409 `model_not_configured`; model fields are read-only until Phase 6.
- Move: changing the department of a department lead clears the lead of the old department (recorded in the audit entry).
- Delete only `draft` or `disabled` (else 409 `agent_in_use`); deleting a lead clears the department lead.
- Audit: `agent.created` / `deleted` (snapshot), `agent.updated`, `agent.status_changed`, `agent.moved` (old → new values). No entry when nothing changed.

Interface:
- Sidebar "AI employees" (with `agents.read`); links from the dashboard and from department pages.
- List: search (Arabic or English), department and status filters, lead badge, model column.
- Profile: description, department, model ("Not connected — Phase 6"), key, dates; status buttons (Active disabled with the reason); tools empty state; responsibilities; instructions (role part + read-only shared rules, expandable); permissions checklist grouped with "Your approval" badges; history (6 latest, "Show more").
- Dialogs: create, edit profile (including moving department, with a warning for leads), edit instructions; delete with confirmation.
- Read-only for roles without `agents.manage` (no buttons, checkboxes and status disabled; the API also refuses).
- Saves update the page in place (no full reload flash).

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 112 tests (22 new for AI employees) | PASS 112/112 |
| 2 | List, filters (department, Arabic and English search, status), detail with role/shared instructions split, unknown key → 404 | PASS |
| 3 | Catalog: 7 approval-required actions, no tools | PASS |
| 4 | Permissions: viewer reads but gets 403 on create/update/delete; anonymous → 401 | PASS |
| 5 | Create: generated key + initials, cleaned responsibilities, permissions in catalog order, shared rules appended, audit; same title → `-2` key | PASS |
| 6 | Create validation (8 cases) + inactive department → 422 | PASS |
| 7 | Update profile/instructions/permissions/responsibilities; audit lists exactly the changed fields; no change → no audit entry | PASS |
| 8 | Shared rules cannot be removed (empty role text) or duplicated (pasted copy) | PASS |
| 9 | Status: active → 409 `model_not_configured`; draft ↔ paused audited as `agent.status_changed`; invalid status / unknown tool → 422 | PASS |
| 10 | Move a department lead → lead of the old department cleared, `agent.moved` audited | PASS |
| 11 | Delete: paused → 409; disabled → deleted; deleting a lead clears it; dashboard total follows | PASS |
| 12 | ESLint, `tsc`, `next build` (profile page: Partial Prerender) | PASS |
| 13 | Browser (Arabic): list 5, search, filters, empty message; status paused → draft, Active disabled; permission saved with message; instructions edited (shared rules stay separate); lead moved with warning and history; delete of a paused employee refused with explanation; create with bad initials → Arabic error, then created as draft; delete → back to list | PASS |
| 14 | Browser: English profile, unknown employee message, dashboard link, "AI employees management" removed from "coming", dark theme; mobile 390 px Arabic and English — no horizontal overflow | PASS |
| 15 | Browser as viewer: no edit buttons, disabled checkboxes and status, no history; API PATCH → 403; no console errors | PASS |
| 16 | Fresh `git clone` of `phase-5/agents` into `PrimeBitWeb AI Company OS` → `setup.ps1` → `db-init.ps1` → `test.ps1` (112 passed, "All checks passed") | PASS |

Bugs found by the tests and fixed:
- Pasting the full instructions (role + shared rules) stored the shared rules twice → the backend drops a pasted copy.
- Every save reloaded the whole profile (loading flash) → the page uses the saved object returned by the API.
- The status-change arrow pointed the wrong way in English → arrow follows the language.

## Known issues

- The 5 seed AI employees have no permissions granted yet; the CEO chooses them on each profile.
- Seed responsibilities and role instructions are in English (instructions for the AI model stay English by design).
- Permissions and approval rules are stored now; they are enforced by the agent runtime in Phases 6–7, when AI employees can actually act.
