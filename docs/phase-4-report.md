# Phase 4 report — Basic frontend and dashboard

Date: 2026-12-24 · Branch: `phase-4/dashboard`

## Objective

A real application interface: layout with sidebar and header, a dashboard built only from backend data, profile, language (Arabic RTL / English LTR), theme (light/dark/system) and basic settings — in the PrimeBitWeb identity.

## Implemented

Backend:
- `GET /api/v1/dashboard/summary` — departments with AI-employee counts, AI employees (status, model connected or not), users, unread notifications, security numbers for the last 7 days, recent activity. Each block only with its read permission.
- `PATCH /api/v1/auth/me` (name, language; audited) and `POST /api/v1/auth/change-password` (policy, signs out other sessions; audited). `/auth/me` now returns `last_login_at`.
- 6 new tests (`tests/test_dashboard.py`).

Frontend (`apps/web`):
- Identity: official SVG logos and icon (from the CEO), brand colours, Barlow + IBM Plex Sans Arabic (self-hosted), zero radius, no shadows, mint rule, label style — same rules as primebitweb.github.io.
- Shell: sidebar (Dashboard, Activity log — only with `audit.read`, System status, Profile, Settings), header with language and theme toggles and account menu, mobile drawer.
- Pages: Dashboard, Activity log (filters, paging), Profile (name, password), Settings (language, theme), System status, bilingual Sign-in.
- `lib/i18n.ts` (all strings in Arabic and English, type-checked), `lib/prefs.tsx` (language/theme applied before paint), `lib/session.tsx` (session; language synced with the account), translated API error codes.
- Loading skeletons, error boxes with retry, empty states; sign-in redirect with safe `?next=`.
- Removed: the Phase 1–3 status-page components (replaced by the new pages).

Docs: `docs/frontend.md` (new), architecture, security, README, roadmap.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 64 tests | PASS 64/64 |
| 2 | ESLint, `tsc --noEmit`, `next build` (8 routes) | PASS |
| 3 | Browser: signed-out deep link `/activity` → `/login?next=/activity` → after sign-in back to `/activity` | PASS |
| 4 | Arabic by default: `lang=ar`, `dir=rtl`; wrong password message in Arabic | PASS |
| 5 | Dashboard numbers equal the API response (AI employees 5, departments 7, users, notifications, sign-ins, failed sign-ins); 5 employees listed with department, status "draft", model "not connected" | PASS |
| 6 | Switch to English → `ltr`, saved on the account; reload keeps language and theme before hydration (no flash) | PASS |
| 7 | Dark theme: navy background; identity check on the page: 0 elements with rounded corners, 0 with shadows, headings in Barlow | PASS |
| 8 | Profile: name saved and shown in the header; password form: mismatch caught in the browser, wrong current password from the server | PASS |
| 9 | Settings: Arabic + light, saved on the account | PASS |
| 10 | Mobile 390 px: drawer navigation; no horizontal overflow on all 5 pages in Arabic and English (10 checks) | PASS |
| 11 | Sign-out from the account menu; protected page afterwards → sign-in | PASS |
| 12 | Backend stopped → clear Arabic error with retry (no blank page) | PASS |
| 13 | Browser console: no errors (expected 4xx and connection-refused excluded) | PASS |
| 14 | Fresh `git clone` into `PrimeBitWeb AI Company OS`: `setup.ps1` → `db-init.ps1` → `test.ps1` (64 passed, "All checks passed") → app opens in Arabic, sign-in, dashboard with official logo | PASS |

Bugs found by the tests and fixed:
- Mobile pages were 578 px wide (grid cards grew to fit the employees table) → cards can shrink; table scrolls inside.
- Next.js 16 "dropped segment" error: the layout hid pages while loading → layout always renders pages; sign-in check moved into each page (`Guard`).
- Server error messages appeared in English on the Arabic interface → error codes translated.

Not tested on Windows itself (the CEO's run is the Windows test).

## Known issues

- Modules in "Coming in later phases" (projects, tasks, CRM, approvals, AI, finance) are not built; they show no numbers.
- Notifications have no screen yet (count only); they arrive with the Approvals & Notifications module in Phase 5.
- Only English and Arabic interface texts; data entered by users is shown as typed.
