# Phase 5.7 report — Approvals and the emergency stop

Date: 2026-12-26 · Branch: `phase-5/approvals`

## Objective

Make every external or irreversible action wait for an explicit decision from the CEO: an approval queue bound to the exact content, an execution guard that later executors must pass, and one company-wide emergency stop.

## Implemented

Database — migration `0009`:
- `approval_requests`:
  - Readable number from a database sequence (`APR-0001`).
  - Action from the external-action catalog, with a risk level fixed per action.
  - Title, exact payload (JSONB) and its SHA-256 fingerprint.
  - Status: pending, approved, rejected, cancelled, expired or executed.
  - Requester: a person or an AI employee (at most one; SET NULL on delete).
  - Optional related lead, client, project or task.
  - Expiry, decision (who, when, note), execution time and note.
  - Database checks enforce: a rejection needs a reason, a decision has a date, an execution has a date, and a related type and id come together.
- `system_controls`: exactly one row, holding the emergency stop, its reason, and who changed it and when.
- Permissions:
  - New: `approvals.read` (CEO, viewer) and `approvals.request` (CEO).
  - Reused: `approvals.decide`, plus `agents.control` for the emergency stop.
  - The CEO now has 22 permissions.

Core (`app/core/approvals.py`):
- Creating a request:
  - Checks the action, size (20 KB) and expiry (1 hour to 30 days, default 3 days).
  - An AI employee can only ask for actions granted on its profile.
- Decisions: approve, reject (reason required), withdraw.
  - Decided requests cannot be decided again.
  - Approving your own request is allowed and recorded as `self_approved`.
- Expiry: waiting requests past their time become `expired`, recorded by the system.
- `consume_approval()` is the guard every executor must call from Phase 7:
  - Allows an approval exactly once, only before it expires, only for the same action and the same fingerprint, and never during the emergency stop.
  - It locks the row, so two workers cannot use one approval.
  - Refusals are audited with the reason.
- Emergency stop:
  - Turning it on needs a reason.
  - While it is on, nothing can be approved and the guard refuses everything.
  - Requests can still be queued and rejected.
- Deleting an AI employee withdraws its open requests.

API:
- `GET /approvals`: filters for status, action, "asked by me" and search (title or `APR-0001`); sorted by soonest to expire or newest; paged.
- Also `catalog`, `summary` and the request detail with payload and fingerprint.
- `POST /approvals`: target, content, and amount + currency for payments and proposals.
- `approve` / `reject` / `cancel`.
- `GET/POST /system/emergency-stop`.
- Dashboard block: waiting count, high risk, expiring within 24 hours, and the next 5.

Interface:
- Sidebar "Approvals".
- Queue page (waiting first, soonest to expire) with filters and "Request approval".
- Request page:
  - Shows exactly what will happen: action, risk, target, amount, content and fingerprint.
  - A notice that approving runs nothing by itself.
  - Decision card with time left; Approve is disabled during the stop; Reject needs a reason.
  - Who asked (person or AI employee), related record, history.
- Emergency-stop card for `agents.control`, and a red banner on every page for everyone while the stop is on.
- Dashboard: "Waiting approvals" KPI and a "Waiting for your decision" card.

Nothing is sent, paid, published or changed outside the system in this phase. The queue and the guard are ready for the AI runtime.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error`: 249 tests, 24 new for approvals | PASS 249/249 |
| 2 | Fingerprint ignores key order; risk follows the action; 12 invalid inputs (action, blank title, target, amount only for money actions, payment needs an amount, currency, expiry, related record, size) | PASS |
| 3 | Approve with a note, reject (needs reason), withdraw; second decision → 409; `self_approved` recorded | PASS |
| 4 | Expiry turns waiting requests to expired (audited by system); filters, search by number, summary, catalog | PASS |
| 5 | Emergency stop: viewer 403; reason required; approve blocked (409) but reject still works; turning off | PASS |
| 6 | Guard: runs once only, refuses a different action or payload, refuses pending, expired, during the stop, unknown; two threads racing → exactly one runs (repeated 3 times) | PASS |
| 7 | AI employee limited to its granted actions; deleting it withdraws its requests; permissions and CSRF; dashboard block | PASS |
| 8 | Migration upgrade → downgrade → upgrade; second `system_controls` row rejected; `schema.sql` regenerated | PASS |
| 9 | ESLint, `tsc`, `next build` (request page: Partial Prerender) | PASS |
| 10 | Browser (Arabic), steps 1–10: empty queue; email request with exact payload and 64-character fingerprint; approve with note → "approved — valid until"; payment: save disabled without amount, "2,500ج" → 2500 → "2,500 EGP"; reject needs reason; withdraw; emergency stop needs reason, banner also on /clients, Approve disabled, API 409; viewer sees the banner, no buttons, API 403; stop off removes the banner; dashboard KPI and waiting card | PASS |
| 11 | Browser, steps 11–14: list filters (waiting / all / payments); expiry → "expired" + history; English + dark; mobile 390 px Arabic and English (queue, request page, dashboard, form) with the banner on, no horizontal overflow; no console errors | PASS |
| 12 | CEO's path: fresh clone of `main` (Phase 5.6, database 0008) + CEO, a client and a task → pull `phase-5/approvals` → db-init (0008 → 0009, +2 permissions, data kept, CEO 22, viewer 9, stop off) → `test.ps1` (249 passed, "All checks passed") | PASS |

Fixed during testing:
- A one-requester check in the database would have blocked deleting AI employees. It is now "at most one" in the database, with exactly one enforced by the service.
- The time-left display read the clock during render, which lint rejected.
- An empty divider in the decision card of rejected requests.
- One list-filter test step depended on leftovers from earlier runs.

## Fix after the CEO's first try (2026-12-28)

Reported: the action list in "Request approval" was empty and saving said "Sign in required".

- Cause: the session had expired (sessions last 12 hours from sign-in) while the page was open. The app only checked the session when it first loaded, so later calls failed quietly.
- Now:
  - Any 401 from the API (other than sign-in itself) ends the session in the app.
  - The app opens the sign-in page with a message explaining the session ended.
  - After signing in, you go back to the same page.
  - These errors now have Arabic text.
  - If the action list can't load, the form shows the reason and a "Try again" button instead of an empty list.
- Tests:
  - Browser: session made 13 hours old while on /approvals → sign-in page with the message → sign in → back to /approvals?sort=newest → 7 actions, choosing works.
  - Action list failing (500) → error + retry → 7 actions.
  - Wrong password still shows the normal sign-in error.
  - The approvals browser test (14 steps) re-run: PASS, no console errors.

## Known issues

- Nothing executes yet; the guard is used only by tests until the AI runtime (Phase 7).
- Requests can't be edited; withdraw and ask again, which keeps the fingerprint honest.
- No notification when a request arrives or is about to expire (module 5.8).
- Sessions still end 12 hours after sign-in, even while working (a security default, `SESSION_TTL_HOURS`); the app now takes you to sign in and back instead of failing quietly.
- Expiry is applied when the queue, a request or the dashboard is opened, not by a background job; the guard always checks the time itself.
