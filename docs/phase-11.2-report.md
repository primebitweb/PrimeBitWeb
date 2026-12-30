# Phase 11.2 report — Email

Date: 2026-12-30 · Branch: `phase-11/email` (from `phase-11/finance-automations`, PR #32)

## Objective

The system can send email from the company's account, for example Gmail with an App password. Each person can also get their own notifications by email. Phase 11 is now split into four parts:

1. 11.1 finance automations;
2. **11.2 email** (this report);
3. 11.3 quotations and invoices by email to clients, after the CEO confirms;
4. 11.4 external connections.

## Decisions (sensible defaults)

**SMTP**
- Any provider works. Gmail needs `smtp.gmail.com:587` with STARTTLS and an **App password**. The SMTP settings live only in `.env`.
- The password is never shown, returned or logged. The screens only say "set" or "not set".

**Outbox**
- Every email is a row in `email_messages`, and the background worker sends it. A slow or broken mail server never blocks a page.
- A failed email is retried after 1, 5 and 30 minutes, then marked failed (4 attempts). A refused address or a missing setup fails at once.
- **Nothing is sent during the emergency stop.**

**Notifications by email**
- Each person picks categories (approvals, tasks, leads, workflows, system) and an address.
- Everything is **off by default**.
- The email uses the person's language (right-to-left for Arabic) and has a button that opens the notification. The notification still appears in the bell.
- Workflow notices use the workflow's Arabic name and the Arabic message.

**Test email**
- The settings page and `scripts/email-test.ps1 -To …` send one right away and answer with a clear reason: `auth_failed`, `connect_failed`, `timeout`, `tls_failed`, `sender_refused`, `recipient_refused`, `send_failed` or `smtp_not_configured`.
- Each reason has an explanation in Arabic and English, such as "use the App password, not your normal password".

**What is emailed**
- **No client is emailed in this phase.** Only people's own notifications and test emails go out.

## Implemented

- **Settings:**
  - `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` (starttls / ssl / none);
  - `SMTP_USERNAME`, `SMTP_PASSWORD`;
  - `SMTP_FROM_EMAIL` (empty = the username), `SMTP_FROM_NAME`;
  - `APP_URL`, used for the links in emails.
- **Migration `0022`:** the `email_messages` table, plus `users.email_categories` and `users.notification_email`.
- **`app/core/email.py`:** sending, error codes, the email layout, notification emails, queueing and delivery.
  - `notify()` queues the emails in the same transaction as the notification.
  - The worker delivers them.
- **API:**
  - `GET /email/status` and `POST /email/test`, for `settings.manage`;
  - `/auth/me` returns and accepts `email_categories` and `notification_email`.
- **Command:** `python -m app.cli email-test --to` and `scripts/email-test.ps1`.
- **Settings page:**
  - an "Email notifications" card for everyone;
  - an "Email account (sending)" card for `settings.manage`, with a test email and the latest emails.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 392 tests (5 new, with a fake SMTP server in the test) | PASS 392/392 |
| 2 | Sending: subject, recipient and sender (with the name), text + HTML. Errors: wrong password → `auth_failed`; no host → `smtp_not_configured`; closed port → `connect_failed`; STARTTLS not offered → `tls_failed`; refused recipient → `recipient_refused` | PASS |
| 3 | Notifications by email: only the person who chose the category gets one, at the chosen address; Arabic and right-to-left; link to the page; sent by `deliver_due`. With a failing server: retried after 1, 5 and 30 minutes, not before; failed after 4 attempts | PASS |
| 4 | Emergency stop: the email stays queued; after the stop is lifted, the next worker pass sends it | PASS |
| 5 | Status shows no password; the test email succeeds and fails with a clear code, both are recorded and audited; the viewer gets 403; profile categories (duplicates removed, unknown category refused), address (bad address refused, empty clears it) | PASS |
| 6 | `email-test` command: sends, or fails with the reason and an App-password hint; never prints the password | PASS |
| 7 | ESLint, `tsc`, `next build` | PASS |
| 8 | Browser, 9 checks with a fake mail server: account card (password never shown); test email arrives; choices saved; a workflow notice arrives by email with the Arabic workflow name; outbox row sent; latest emails list; viewer doesn't see the account card; mobile; no page errors | PASS 9/9 |
| 9 | Upgrade of a database at 11.1 (0021) with data → 0022: existing users get email off (`[]`); `email-test.ps1` without settings answers `smtp_not_configured` with the fix; `test.ps1` "All checks passed" | PASS |

## Known issues

- **Not tested against real Gmail from here.** The build environment can't reach Gmail. The CEO runs `email-test.ps1` once on his PC, and it says exactly what is wrong if anything is.
- **Links point to `APP_URL`** (`http://localhost:3000`). They open only on the PC that runs the system, until it is reachable from outside (11.4).
- **The worker sends emails.** If `WORKFLOW_WORKER=false`, queued notification emails wait. The test email is sent directly.
- **No daily digest yet.** Each notification is one email, so pick categories accordingly.
