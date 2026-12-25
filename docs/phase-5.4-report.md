# Phase 5.4 report — CRM and Leads

Date: 2026-12-25 · Branch: `phase-5/leads` (built on `phase-5/clients-phone`, PR #8)

## Objective

Track potential clients from first contact to signed client: stage, value, next follow-up, the log of what was done, and one-click conversion into a client — with permissions, validation and a full change history. Nothing here contacts anyone automatically.

## Implemented

Database — migration `0006`:
- `leads`: company/person, contact, email, phone (E.164), website, location, service wanted, source, stage, estimated value + currency, lost reason, notes, next follow-up (date-time + note), account manager, creator, converted client + date.
- `lead_activities`: kind (call, WhatsApp, email, meeting, note), text, when it happened, who recorded it; deleted with the lead.
- Database rules: stage list; lost needs a reason; value ≥ 0; currency list (EGP, USD, EUR, SAR, AED, KWD, QAR, GBP); phone format; a client link needs a conversion date; users or clients removed → SET NULL.
- Permissions `leads.read` (CEO, viewer) and `leads.manage` (CEO), added by `db-init`.
- Setting `COMPANY_TIMEZONE` (default `Africa/Cairo`) decides what "today" means; `tzdata` added because Windows has no time-zone data for Python.

API (`app/api/v1/leads.py`): list with search (incl. phone in any format), stage (one, several, or "open"), source, account manager, follow-up (overdue / today / next 7 days / none), sort (newest, next follow-up, value, name), paging; pipeline summary; detail; create; update; delete; activity log (list, add, remove); convert.
- Rules: a new lead cannot start as "won" (won = converted); lost needs a reason; reopening clears the reason; won/lost clears the follow-up; a follow-up cannot be set on a closed lead; an activity cannot be dated in the future; a converted lead stays "won".
- Convert: needs `leads.manage` and `clients.manage`. Creates a client from the lead (name, contact, email, phone, website, location, source, active account manager, service + notes — "Service:" written in the converting user's language). If a client with the same name or email exists → 409 with that client, so the screen offers to link instead. Linking an existing client is supported. If the client is deleted later, the lead keeps its "won" stage and conversion date and can be converted again.
- Audit: `lead.created`, `lead.updated`, `lead.stage_changed`, `lead.follow_up_set`, `lead.activity_added`, `lead.activity_deleted`, `lead.converted` (+ `client.created` with `from_lead`), `lead.deleted`.
- Dashboard summary: `leads` block (open count, open value per currency, follow-ups overdue and due today, next 5 due).

Interface:
- Sidebar "Leads". Pipeline board: a column per open stage with count and value per currency, cards with service, value, account manager and follow-up marker (red overdue, amber today); won/lost totals. List view with filters, sort and paging. Total open pipeline value at the top.
- Lead page: stage buttons; "Won — make client" (dialog; offers linking when the client exists; disabled with an explanation without client permission); mark lost (reason required) / reopen; next follow-up with quick picks (tomorrow 10:00, in 3 days, next week), change, clear; contact with WhatsApp link; details; notes; activity log (kind buttons, text, optional time, remove with confirmation); history. A converted lead shows a link to its client.
- New/edit lead dialog: all fields, phone with country code, value + currency (invalid amounts block saving), optional first follow-up.
- Dashboard: "Open leads" KPI (overdue · today) and a "Follow-ups due" card linking to each lead. "Sales pipeline" removed from "Coming in later phases" (replaced by "Quotations and proposals — Phase 9").
- Amounts are shown as "45,000 EGP" / "1,200 USD" in both languages (currency symbols like "US$" flip inside Arabic text).

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 184 tests (27 new for leads) | PASS 184/184 |
| 2 | Create full lead (cleaning, E.164 phone, website, value, follow-up, owner, audit) and 12 invalid inputs (empty name, start as won, lost without reason, bad stage/currency, negative / 3-decimal / too-large value, bad phone, dangerous website, follow-up without time zone, unknown owner) | PASS |
| 3 | Stage flow with audit; lost needs reason and clears follow-up; no follow-up on closed lead; reopen clears reason; follow-up-only change has its own action | PASS |
| 4 | Follow-up filters overdue / today / week / none and summary counts computed in Africa/Cairo; sort by next follow-up | PASS |
| 5 | List filters (several stages, open, source, city, phone search), value sort, pipeline values per currency | PASS |
| 6 | Activities: add (trimmed, author), list newest first, count, future date → 422, bad kind / blank → 422, remove (audited), wrong lead → 404, removed with the lead | PASS |
| 7 | Convert: client created with lead data, audit on both; second convert → 409; stage locked; same name → 409 with existing client, same email → 409, link to existing, unknown client → 422 and nothing changed; deleting the client keeps the lead's history and allows converting again; inactive owner not carried over | PASS |
| 8 | Permissions: viewer reads only (403 on every change incl. activities and convert); anonymous 401; a role with leads but not clients can edit leads but not convert (403) | PASS |
| 9 | Dashboard leads block for CEO, viewer; no clients block for a role without clients.read; time-zone setting validated | PASS |
| 10 | ESLint, `tsc`, `next build` (lead page: Partial Prerender) | PASS |
| 11 | Browser (Arabic, Cairo time): empty state; create (bad amount blocks save) with follow-up; stages; activities (future rejected with Arabic message, remove); follow-up "next week" + note; lost (button disabled without reason), follow-up cleared; reopen; board columns, totals, lost count; list overdue filter and phone search; dashboard KPI and overdue follow-up; convert → client page with phone and service note; duplicate name → link offered and linked | PASS |
| 12 | Browser: English + dark lead page, unknown lead, delete → back to list; mobile 390 px Arabic and English (board, lead page, dashboard, form) — no horizontal overflow; viewer sees no edit/convert/log form, stage disabled, API PATCH 403; no console errors | PASS |
| 13 | CEO's path: fresh clone of `main` (Phase 5.3) → setup → db-init (0004) + clients with old-style phones → pull `phase-5/leads` → setup (new packages) → db-init (0004 → 0006, +2 permissions, phones converted) → `test.ps1` (184 passed, "All checks passed") | PASS |

## Known issues

- No drag-and-drop on the board: the stage is changed on the lead page (works the same on mobile and with a keyboard).
- No reminders by email or notification yet: overdue and today's follow-ups show on the dashboard and in the list filters. Notifications come with the notifications work in a later phase.
- Exchange rates are not converted: pipeline value is shown per currency.
- This branch contains the phone work of PR #8; merging #8 first keeps the history tidy, merging this one alone includes it.

## Follow-up (2026-12-25) — estimated value field

Reported after testing on the CEO's PC: the currency list took the whole width and the amount box was a tiny square.
- Cause: the shared input style sets full width, which overrode the currency list's width. The currency list is now fixed at 88 px and the amount box takes the rest (measured in the browser: 215 px on desktop, 220 px on a 390 px phone; a 9-character amount is fully visible).
- The amount box now accepts numbers only, as requested: letters, spaces and commas are dropped while typing or pasting, Arabic-Indic digits (١٢٣) become 0-9, one decimal point with at most 2 decimals, at most 10 whole digits, leading zeros removed, a trailing point removed when leaving the field. The API still validates the value.
- Tested in the browser (typing letters, "12,500", "45000.759", "١٢٥٠٠٠٫٥", "1.2.3", "00042", 14 digits, "7.", pasted "EGP 9,999.99", save → "15,000.50 USD") and the full leads browser test again (all steps pass, no console errors).
