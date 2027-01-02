# Phase 14 report — Final quality assurance

**Date:** 2027-01-02 · **Branch:** `phase-14/final-qa` · **Migration:** none · **New packages:** none

## Objective

Check the whole system end to end before daily use: security of every route, browser safety, packages and secrets, every browser test from Phases 4–13, speed with a large amount of data, and the one missing operational piece: database backups and restore.

## Implemented

| Area | What |
|---|---|
| Route protection test | `tests/test_security.py` walks every API route (172 in the OpenAPI schema, plus the one hidden route): signed out → 401 except the public ones; a `viewer` → 403 on every change except their own account, notifications and cancelling their own requests; every change from another site's origin → 403 (the website form checks its own key). A new route without a permission fails the tests. |
| Safety headers | API: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api/v1/*`. Web (`next.config.ts`): `X-Frame-Options`, CSP `frame-ancestors 'none'; base-uri 'self'; object-src 'none'`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` (camera, microphone, location, payment off). |
| Backups | `app/core/backup.py` + `python -m app.cli backup / restore` + `scripts/backup.ps1`, `scripts/restore.ps1`. `pg_dump -Fc`, checked with `pg_restore --list` after writing, newest 14 kept, written as `.part` first so a cut-off backup never looks complete. `run.ps1` makes one by itself when the newest is older than 20 h (a failure only warns). Restore: refuses while the API runs, asks to type `RESTORE`, saves the current data first (`-before-restore`), runs in one transaction, then migrates (an older backup works). The password goes to `pg_dump` through its environment, never the command line. `backups/` is git-ignored. |
| Packages | `npm audit fix` (2 moderate, development-only: minimatch, @isaacs/nonrecursive-glob-match) → 0. |
| Docs | New `docs/operations.md` (daily use, updating, backups and restore, moving to a new PC, emergency stop, troubleshooting); README (status, scripts, link); `security.md` (final checks); roadmap. |

## Tests executed

| Check | Result |
|---|---|
| Backend (pytest) | **464 passed** (457 + 4 security + 3 backup) |
| `tsc --noEmit`, `eslint .`, `npm run build` | clean |
| `pip-audit -r requirements.txt` | no known vulnerabilities |
| `npm audit` (all, after fix) | 0 vulnerabilities |
| Secrets in git history | none (only the documented example `SMTP_PASSWORD=abcdefghijklmnop` in setup.md) |
| Headers on a running system | present on `/login` (web) and `/api/v1/health` (API) |
| `backup.ps1` / `restore.ps1` with PowerShell 7 | backup written and checked; `-IfOlderThanHours` skips; restore refuses while port 8000 is in use, refuses a missing file, cancels on anything but `RESTORE`; a real restore removed a row added after the backup and kept the `-before-restore` copy |
| Speed: 3,000 clients, 20,000 leads, 500 projects, 10,000 tasks, 3,000 invoices, 200,000 activity entries, 20,000 notifications, 5,000 messages | all 43 list/report pages of the API answer in **≤ 45 ms** (slowest: messages 45 ms, dashboard 37 ms, lead report 34 ms); searches, filters and the last page of leads ≤ 45 ms. No index needed. |
| Browser regression (every script from Phases 4–13, each on a new empty database) | see below |

### Browser regression

Each script ran on a new database with the CEO, viewer and partner accounts and the first five AI employees active (as on the CEO's PC), with the settings it needs (fake AI, fake SMTP, push keys, website form).

- **Passed (33):** e2e4, 5, 7\*, 10, 11\*, 12, 13, 13b, 14, 15, 16, 18, 20, 21, 23, 25, 30, 31, 32, 33, 34, 35, 36, 38, 41, 42, 43, 44, 45, 46, 47, 48, session.
- **Out of date because the app changed on purpose (no bug):**
  - e2e, e2e2, e2e3, e2e3b: Phase 0–2 status page without sign-in (sign-in arrived in Phase 3; the status page is covered by e2e4).
  - e2e6: expects an AI employee with no tools (tools arrived in Phase 7).
  - e2e9: lead delete is now a dialog with a reason (11b.1).
  - e2e22 (1 of 17): Laila's tools for a lead now include services and prices (10.1).
  - e2e26–29 (1 check each): the "coming phases" text on the dashboard.
  - \*e2e7, e2e11: click the sidebar by text, which now matches a group name; with the link's address instead they pass.
  - e2e17, e2e19: look-ups of data from earlier test runs, not tests.
- Scripts from before the sidebar groups (13.1) click sidebar links directly; the test harness opens the groups first, as a person does.

## Known issues

- Backups are on the same disk as the system; copying the `backups` folder elsewhere weekly is manual (operations.md says so).
- `.env` is not in the backup, on purpose (secrets); the guide asks to keep a copy.
- Backups need PostgreSQL's command-line tools (installed by default with PostgreSQL); without them `run.ps1` warns and starts anyway, and the backup tests are skipped.

## Default choices (documented, not asked)

- 14 backups kept; automatic backup when the newest is older than 20 h (so a daily start always makes one).
- `-before-restore` backups are never deleted automatically.
- Restore refuses while the system is running instead of stopping it.
