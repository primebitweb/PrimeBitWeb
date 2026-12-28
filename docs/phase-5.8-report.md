# Phase 5.8 report — Notifications

Date: 2026-12-28 · Branch: `phase-5/notifications`

## Objective

Tell people what needs their attention inside the system: approval requests and decisions, tasks assigned or late, lead follow-ups, and the emergency stop. Notifications are in-app only; nothing is sent outside.

## Implemented

Database — migration `0010` on the existing `notifications` table (Phase 2):
- `params` (JSONB): the values the interface puts into the reader's language.
- `entity_type` / `entity_id`: the record the notification is about (both or neither).
- `dedupe_key`: unique per user when set, so a reminder appears once.
- Index for "newest first per user".
- No new permissions: `notifications.read` (CEO, viewer) covers your own notifications.

Core (`app/core/notify.py`):
- Notifications are written in the same transaction as the change they report.
- They go only to active users allowed to open what they link to, and never to the person who did it.

| Event | Who is told |
|---|---|
| Approval requested (by a person or an AI employee) | everyone with `approvals.decide`; high risk shows as a warning |
| Approved / rejected / withdrawn | the person who asked (if someone else decided) |
| Expiring within 24 h (reminder, once) | everyone with `approvals.decide` |
| Expired without a decision (once) | the person who asked |
| Task assigned (new or reassigned) | the assignee (not when you assign yourself) |
| Task done | the person who created it (if someone else finished it) |
| Task due today / overdue (reminder, once per due date) | the assignee |
| Lead follow-up time reached (reminder, once per follow-up time) | the lead's owner, or whoever added it if it has no owner |
| Emergency stop on / off | every other active user |

How reminders run:
- They are created when the bell, the notifications page or the dashboard is opened. Background jobs arrive in Phase 8.
- At most 20 per kind per run.
- Read notifications older than 90 days are removed.

Fixed on the way: turning the emergency stop off recorded an empty "previous reason" in the audit log (5.7). It now keeps the reason.

API:
- `GET /notifications`: all or unread, by category, paged, with unread counts per category.
- `GET /notifications/unread`: count + latest 8, used by the bell.
- `POST /notifications/{id}/read`, `/unread`, and `POST /notifications/read-all` (optionally per category).
- Someone else's notification answers 404.
- The dashboard runs the reminders before counting unread notifications.

Interface:
- **Bell in the header:**
  - Shows the unread count and a panel with the latest 8, plus "mark all read" and "view all".
  - Refreshes every minute while the tab is visible, on focus, and after changes.
  - Opening a notification marks it read and goes to what it is about.
- **Notifications page:**
  - All / unread; filter by type (approvals, tasks, leads, system) with unread counts.
  - Mark one read or unread; mark all read (per type); paging.
  - The list refreshes when something new arrives.
- **Texts** are shown in the reader's current language. Each value (name, title) is isolated, so Arabic and English mix correctly.
- **Dashboard:** the unread notifications card links to the page.

Also in this branch:
- The session-ended fix from 2026-12-28 (it was pushed after PR #13 had been merged).
- The Lead Generation Center vision file and its roadmap row (Phase 11b, planned).

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error`: 270 tests, 21 new for notifications | PASS 270/270 |
| 2 | Approval requested → deciders only (not the requester, not the viewer); high risk = warning; approved / rejected / withdrawn → requester; deciding or withdrawing your own → nobody; AI employee request names the AI employee | PASS |
| 3 | Expired → requester once; expiring within 24 h → deciders once (repeat runs add nothing) | PASS |
| 4 | Emergency stop on/off → everyone else (viewer included); audit keeps the previous reason | PASS |
| 5 | Task assigned / reassigned → assignee, not yourself, not on other edits; done → creator; overdue and due-today reminders once, new past due date → new reminder; done and future tasks → none | PASS |
| 6 | Lead follow-up due → owner once; future, lost, or no owner (→ whoever added it) | PASS |
| 7 | Filters, unread per category, read / unread / read-all (per category), paging newest first; only your own (404, read-all scoped); 401 signed out; cross-site POST 403; invalid category 422; old read removed, old unread kept; inactive users get nothing; dashboard count includes reminders | PASS |
| 8 | Migration upgrade → downgrade → upgrade; `schema.sql` regenerated | PASS |
| 9 | ESLint, `tsc`, `next build` | PASS |
| 10 | Browser (Arabic), second user "Mona Adel" acting through the API: bell 5 = dashboard card 5; panel texts in Arabic with names and titles; opening the approval notification goes to the request and the bell drops to 4; page filters (tasks only), overdue detail "TSK-… · كان ميعادها 27 ديسمبر"; toggle read updates the bell; mark all read → bell clears, unread shows "مفيش حاجة جديدة"; a new request while the page is open appears on the bell and in the list | PASS |
| 11 | Browser: English + dark; mobile 390 px Arabic and English: no horizontal overflow, bell panel inside the screen; viewer sees only the emergency notifications; no page errors (the only 401 is the sign-in page checking for an existing session, as before) | PASS |
| 12 | Approvals browser test (14 steps) and the session-ended test re-run with the new header | PASS |
| 13 | CEO's path: fresh clone of `main` (Phase 5.7, database 0009) + CEO, a client, an overdue task and an old notification → pull `phase-5/notifications` → db-init (0009 → 0010, data kept, old notification gets empty values and shows its stored title) → `test.ps1` (270 passed, "All checks passed") | PASS |

Found and fixed during testing:
- A notification saved before this phase (no values) would have shown "—" for the name; it now shows its stored title.
- A new notification arriving while the notifications page was open updated the bell but not the list. The bell now tells the page to refresh when its count changes.

## Known issues

- In-app only. No email, WhatsApp or browser push notifications yet; sending outside the system belongs to Phase 11 and goes through approvals.
- Reminders are created when someone opens the system, not at an exact time. Background jobs come in Phase 8.
- No per-person settings yet to mute a type of notification.
- The bell checks every minute, so a new notification can take up to a minute to appear (immediately on focus).
- Projects and clients don't notify yet: their events (for example a milestone due) can be added when there are more people on the team.
