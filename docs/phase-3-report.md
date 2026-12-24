# Phase 3 report — Authentication and security

Date: 2026-12-24 · Branch: `phase-3/auth`

## Objective

Real sign-in with secure password storage and sessions, role-based permission checks on protected endpoints, brute-force protection, and audit entries for every security event.

## Implemented

- Migration `0002`: `sessions` table (hashed tokens, expiry, revocation, IP, user agent); `users.failed_login_attempts`, `users.locked_until` (+ check constraint).
- `app/core/security.py` — Argon2id hashing with automatic re-hash, password policy, 256-bit session tokens, SHA-256 token hashes.
- `app/core/deps.py` — `get_db`, `get_auth` (cookie → session → active user → roles and permissions), `require_permission()` (403 + audit).
- `app/core/audit.py` — audit writer (actor, validated IP, request id).
- `app/api/v1/auth.py` — `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`; uniform answer for wrong password / unknown email; lockout.
- `app/api/v1/audit_logs.py` — `GET /audit-logs` (`audit.read`), cursor paging, action filter.
- `GET /system/overview` now requires sign-in.
- `OriginCheckMiddleware` (CSRF), database-outage → 503 handler.
- `app/cli.py` — `create-user`, `set-password` (unlocks + signs out all sessions), `list-users`; hidden password prompt.
- Scripts: `scripts/create-admin.ps1`, `scripts/set-password.ps1`.
- Frontend: `/login` page; "Signed in as … / Sign out" bar; Database contents and Recent security events shown only when signed in (events only with `audit.read`); API client sends the session cookie and maps error codes.
- Settings: `SESSION_TTL_HOURS`, `SESSION_COOKIE_SECURE`, `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCK_MINUTES` (+ `.env.example`).
- Docs: `docs/security.md` (new), setup, database, architecture, README, roadmap.
- Dependencies: `argon2-cffi==25.1.0`, `email-validator==2.4.0` (Windows wheels verified for Python 3.11–3.13).

## Tests executed (Linux, Python 3.13, Node 22, PostgreSQL 16 with password authentication)

| # | Scenario | Result |
|---|---|---|
| 1 | `pytest -W error -rA` — 58 tests (20 new auth tests, 1 upgrade test, 1 settings test) | PASS 58/58, repeated runs stable |
| 2 | Successful login: HttpOnly + SameSite=Lax cookie, 12 h, permissions returned, audit entry | PASS |
| 3 | Wrong password vs unknown email: identical 401 body, no cookie, both audited with reason | PASS |
| 4 | Inactive user cannot sign in; deactivating a signed-in user ends access | PASS |
| 5 | Invalid input (bad email, missing password) → 422 | PASS |
| 6 | Lockout after N failures → 429 even with the right password; unlocks after expiry; counter reset | PASS |
| 7 | Protected routes without session → 401; health stays public | PASS |
| 8 | Viewer → 403 on audit log + `auth.permission_denied` entry; CEO reads audit log with paging and filter | PASS |
| 9 | Logout revokes session (replayed cookie rejected); expired and forged tokens rejected | PASS |
| 10 | Token stored only as SHA-256; password stored as `$argon2id$` | PASS |
| 11 | Secure cookie in production; foreign `Origin` on POST → 403 | PASS |
| 12 | CLI: password policy, duplicates, unknown role; `set-password` unlocks and signs out | PASS |
| 13 | Upgrade of an existing Phase 2 database (0001 + data) to 0002 keeps all data | PASS |
| 14 | Browser: anonymous view, wrong password message, CEO sign-in with security events, sign-out (session revoked), viewer (no audit card, API 403), lockout message; cookie HttpOnly / Lax on localhost; no console errors | PASS |
| 15 | Hidden password prompt in a real terminal: mismatch, too short, success, duplicate; password never echoed | PASS |
| 16 | CEO's path: Phase 2 database (0001, seeded) → fresh `git clone` of `phase-3/auth` into `PrimeBitWeb AI Company OS` → `setup.ps1` → `db-init.ps1` (upgraded to 0002, data kept) → create CEO → `test.ps1` (58/58, All checks passed) → browser sign-in shows CEO, schema 0002, security events | PASS |

Bugs found by the tests and fixed in this phase:
- Login crashed when the client address was not a valid IP (stored in an INET column) → IP is validated, otherwise not recorded.
- An empty `SESSION_COOKIE_SECURE=` line would stop the API from starting → empty means automatic; the example line is commented.
- CLI error printing crashed on exceptions without a message → fixed; Ctrl+C / end of input prints "Cancelled."

Not tested on Windows itself: `create-admin.ps1` / `set-password.ps1` end to end (PowerShell 7 on Linux cannot drive a hidden prompt in this environment; the PowerShell part and the Python prompt were tested separately).

## Known issues

- No per-IP rate limit across different emails yet (planned before any internet deployment).
- Users can only be created from the command line; user management in the UI comes with Phase 5 / HR.
- The interface is still the technical status page, in English only (Phase 4).
