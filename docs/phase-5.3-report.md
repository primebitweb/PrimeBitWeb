# Phase 5.3 report — Clients

Date: 2026-12-24 · Branch: `phase-5/clients`

## Objective

Keep PrimeBitWeb's clients in the platform for real: add, find, filter, open, edit, change status and delete clients — with permissions, validation, duplicate protection, paging and a full change history. Leads and the sales pipeline are the next module (5.4); projects, quotations and invoices will link to clients in their own modules.

## Implemented

Database — migration `0004`:
- `clients` table: name, contact person, email, phone/WhatsApp, website, country, city, industry, source, status, preferred language, notes, account manager (`owner_user_id`), creator. UUID key, `updated_at` trigger.
- Rules in the database: name not blank and unique (case-insensitive); email unique when present (case-insensitive); status `active` / `on_hold` / `former`; source `referral` / `website` / `social_media` / `freelance_platform` / `outreach` / `event` / `other`; language `ar` / `en`; users removed → SET NULL.
- Permissions `clients.read` (CEO, viewer) and `clients.manage` (CEO), added to existing databases by `db-init`.

API (`app/api/v1/clients.py`):
- `GET /clients` — search (name, contact, email, phone, city, country), filters (status, source, account manager or "none"), sort (name / newest), paging (`limit` ≤ 100, `offset`, `total`).
- `GET /clients/{id}`, `POST`, `PATCH`, `DELETE`.
- Cleaning: extra spaces removed, empty fields stored as empty, email lower-case, website gets `https://` when missing.
- Checks: email format; phone (digits with + spaces dashes brackets, at least 6 digits); website only http/https with a real domain, no user/password in the link; account manager must be an active user; duplicate name / email → 409.
- Audit: `client.created` / `client.deleted` (snapshot), `client.updated`, `client.status_changed` (old → new). Long notes are shortened to 200 characters in the log. No entry when nothing changed.
- Dashboard summary: new `clients` block (total, by status, new in 30 days), only with `clients.read`.

Interface:
- Sidebar "Clients"; dashboard KPI "Active clients" (of total · new in 30 days); "Clients" removed from "Coming in later phases".
- List: search (waits for a pause in typing), status/source/account-manager filters, sort, 25 per page with previous/next; previous results stay visible (dimmed) while the next page loads; empty state with "New client".
- Client page: contact (email, phone and website are clickable), status buttons, details, notes, a note that projects/quotations/invoices will appear when those modules exist, history.
- Create / edit dialog (all fields, account manager list), delete with confirmation; errors in Arabic/English next to the field.
- Read-only for roles without `clients.manage`.

Fixes to shared parts found while testing this module:
- Dialogs moved the cursor back to the first field whenever the page behind them re-rendered (e.g. when a list finished loading). Text typed in another field could land in the name field. Dialogs now focus only when they open. This also fixes the department and AI-employee dialogs.
- In Arabic, history lines mixing an email and a date were displayed in scrambled order → isolated (`<bdi>`) on the dashboard, department, AI-employee and client pages.
- The "name already used" message mentioned departments → now generic.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 141 tests (29 new for clients) | PASS 141/141 |
| 2 | Create full client (cleaning, lower-case email, website scheme, owner, creator, audit) and minimal client (defaults) | PASS |
| 3 | Create validation (15 cases): empty/blank name, bad email, bad phones, dangerous/invalid websites, unknown status/source/owner, duplicate name (any case), duplicate email (any case), notes too long; inactive owner | PASS |
| 4 | List: name order, source/status filters, search by city/contact/phone, paging totals, newest-first, "no account manager", bad parameters → 422 | PASS |
| 5 | Update: audit lists exactly the changed fields; status alone → `client.status_changed`; rename in other case allowed; duplicates → 409; null for required → 422; no change → no audit | PASS |
| 6 | Delete (audit snapshot kept, second delete → 404); unknown / malformed id → 404 | PASS |
| 7 | Permissions: viewer reads, 403 on create/update/delete; anonymous → 401; foreign Origin → 403 | PASS |
| 8 | Dashboard clients block for CEO and viewer | PASS |
| 9 | Migration matches models; `schema.sql` regenerated; upgrade from 0001 test | PASS |
| 10 | ESLint, `tsc`, `next build` (client page: Partial Prerender) | PASS |
| 11 | Browser (Arabic): empty state; create with bad phone → Arabic error, then created; duplicate name and email → Arabic errors; 28 clients → 2 pages; search, filters, empty filter result; status change; edit; history; dashboard KPI | PASS |
| 12 | Browser: cursor stays in the field being typed while the list reloads behind the dialog (fails on the old dialog code, passes now) | PASS |
| 13 | Browser: English + dark client page, unknown client message, delete → back to list; mobile 390 px Arabic and English (list, client page, dashboard, edit form) — no horizontal overflow | PASS |
| 14 | Browser as viewer: no edit/delete buttons, status disabled, no history; API PATCH → 403; no console errors | PASS |
| 15 | Same browser test run 3 times in a row | PASS 3/3 |
| 16 | CEO's path: fresh clone of `main` (Phase 5.2) → setup → db-init (0003) → CEO account → pull `phase-5/clients` → db-init (0003 → 0004, +2 permissions, account kept) → `test.ps1` (141 passed, "All checks passed") | PASS |

## Known issues

- Country is free text (no fixed list yet).
- A client can be deleted at any time for now; when projects and invoices exist (5.5, 10), deleting a client that has them will be blocked and "Former" status should be used instead.
- Importing clients from a spreadsheet is not part of this module.

## Follow-up (2026-12-25) — phone numbers by country

Requested after testing: the phone field accepted any digits. Now:
- The form has a country list (Arabic or English names, Egypt and Arab countries first) and a number box. The number is checked live against the chosen country's rules (length and starting digits); an invalid number shows the reason and an example, and Save stays disabled. Pasting a full `+966…` number switches the country.
- The API checks again with the same rules (Python `phonenumbers` 9.0.46; browser `libphonenumber-js` 1.13.19, both Google libphonenumber data) and stores the number in one international format (`+201001234567`). The database only accepts that format.
- Migration `0005` converts existing numbers (numbers without a country code are read as Egyptian). A number that is not valid is removed from the phone field and kept at the end of the client's notes so nothing is lost.
- Search finds numbers however they are typed (`0100 123`, `+20 100`, `0020…`).
- The client page shows `+20 100 123 4567` (the usual Egyptian grouping) with a WhatsApp link.

Tests: 157 backend tests (16 new: valid and invalid numbers for Egypt, Saudi Arabia, UAE, USA, landlines, national numbers with country, update, search); migration tested on a copy of real data (valid, national and invalid numbers), the constraint, downgrade and upgrade; browser test (letters, too short, wrong country, pasted +966, display, WhatsApp link, edit form, search) run in Arabic/English, mobile and as viewer; the direction of numbers inside Arabic text was measured in the browser.
