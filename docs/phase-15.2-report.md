# Phase 15.2 report: reading replies from the inbox

**Date:** 2027-01-02 · **Branch:** `phase-15.2/inbox` · **Migration:** 0034 · **New packages:** none (Python's own `imaplib`)

## Objective

When a lead or client answers an email from an AI employee, the system should know. It reads the company inbox (the same Gmail account it sends from), read-only. It:

- moves the lead to *responded*;
- stops the follow-ups still waiting for it;
- tells the CEO;
- handles «إلغاء» answers and emails that came back.

## Implemented

- **Migration 0034:**
  - a new `inbound_emails` table;
  - `outbound_messages.email_ref`, the Message-ID we sent (from now on `send()` returns it);
  - on `system_controls`, where the last check stopped (UIDVALIDITY + UID), when it ran, and its last problem.
- **`app/core/inbox.py`:**
  - **IMAP:** `EXAMINE` and `BODY.PEEK` only, so nothing in the mailbox changes.
  - **New emails only:** it reads from the last UID it saw; the first check, or a renumbered folder, reads the last 14 days. At most 200 emails per check, and at most 1 MB of each email.
  - **Headers first:** the body is downloaded only for emails about us:
    - a reply to one of our messages (In-Reply-To / References);
    - an email from a known lead or client, or an address we wrote to;
    - a bounce.
  - **What it does with them:**
    - **reply:** the text without the quoted part (Gmail Arabic and English, `>`, Outlook); the lead moves to *responded*, gets a follow-up today and the reply in its history; follow-ups still waiting are cancelled (with their approvals); notification `lead.replied`;
    - **unsubscribe:** a short answer (≤ 80 characters) with إلغاء / الغاء / unsubscribe / stop / remove me; the address goes on do-not-contact and every message waiting for it is cancelled; notification `lead.unsubscribed`;
    - **auto_reply** (`Auto-Submitted`, `X-Autoreply`, `Precedence`, "Automatic reply" subjects): kept, changes nothing;
    - **bounce** (mailer-daemon, `multipart/report`): matched to our message by its Message-ID; the message is marked `bounced`; notification `message.bounced`.
  - **Skipped:** our own emails; the same Message-ID is never kept twice.
  - **When it runs:** the worker checks every `INBOX_POLL_MINUTES` when `INBOX_READ=true`. Failures are kept for the screen and never stop the worker.
- **Settings:**
  - `INBOX_READ` (off by default), `IMAP_HOST` (imap.gmail.com for smtp.gmail.com), `IMAP_USERNAME` and `IMAP_PASSWORD` (they default to the SMTP account), `IMAP_FOLDER`, `INBOX_POLL_MINUTES`, `INBOX_FIRST_DAYS`;
  - `.env.example` is updated;
  - the test setup pins these settings.
- **API:**
  - `GET /inbox` (filters), `GET /inbox/status`, `POST /inbox/check` (`approvals.decide`);
  - each message has `replies`.
- **CLI / script:** `python -m app.cli inbox-test` and `scripts/inbox-test.ps1` sign in and count; they read nothing and change nothing.
- **Screens:**
  - a **Replies** page (sidebar): a status card with **Check now**, filters, and for each email the lead / client link and the message it answers;
  - on the message card, the reply and the "came back" note;
  - Arabic and English notifications.

## Tests executed

| Check | Result |
|---|---|
| Backend (pytest) | **471 passed**: +4 in `test_inbox.py`, using a fake IMAP server that records every command |
| What the backend tests cover | A reply (quoted part removed, lead responded, follow-up cancelled, notification); «إلغاء» (do-not-contact, waiting messages cancelled); an auto-reply (nothing changes); a bounce (message marked, notification). The newsletter's body is never downloaded, our own email is skipped, and no STORE / COPY / MOVE / EXPUNGE / SELECT is sent. The next check reads only new email; a renumbered folder reads again without keeping anything twice. The API, the viewer's 403, INBOX_READ off, a wrong password (the problem is shown and the worker doesn't crash), the poll interval, the settings defaults, HTML and "On … wrote:" replies, and the opt-out rules. |
| Migration 0034 | up, down, up; `alembic check` clean |
| `tsc`, `eslint`, `npm run build` | clean |
| Browser e2e50 (new) | **15/15**: sidebar; Check now; the list (reply without its quoted part, no newsletter, the «إلغاء» answer); filter; the lead responded and do-not-contact; the reply on the message and on the lead; notifications; **read by itself in 60 s** by the worker; read-only; phone; viewer |
| Regression | e2e47 14/14, e2e48 14/14, e2e49 15/15 |

## Known issues

- Replies are read; answering them is still done by hand. A later step could have Hassan or Laila draft the answer.
- Detecting «إلغاء» relies on the answer being short. A longer email that asks to stop is kept as a reply: read it and add the address to do-not-contact yourself.
- WhatsApp replies aren't read.
- During the emergency stop the worker stops, so the inbox isn't read until the stop is lifted.
