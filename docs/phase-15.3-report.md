# Phase 15.3 report: scheduled follow-ups

**Date:** 2027-01-02 · **Branch:** `phase-15.3/follow-ups` · **Migration:** 0035 · **New packages:** none

## Objective

When a lead Laila wrote to doesn't answer, she follows up by herself after a set number of days, up to a limit. Each follow-up goes the same way as any other message, with the same approvals and limits. A reply stops them, and after the last one the CEO decides what to do.

## Implemented

- **Migration 0035:** `outbound_messages.scheduled`.
- **Setting on the employee:** `agents.messaging.follow_ups` holds `on`, `after_days` (1–30), `max` (1–3), and who turned it on and when.
  - New `PUT /agents/{key}/follow-ups` (`agents.manage`; only for employees who write follow-ups).
  - `GET …/messaging` now shows the setting and how many leads are due.
  - Turning email sending on or off keeps the setting.
- **`schedule_follow_ups`** (`app/core/messaging.py`), run by the worker every 5 minutes, after the inbox is read:
  - It looks at leads that are *contacted*, whose follow-up date has come, and that have a sent first message or follow-up.
  - It skips leads that still have an open message.
  - It asks for a `follow_up` on the channel of the last message (email or WhatsApp), marked `scheduled`, in the name of whoever turned the follow-ups on.
  - Email follow-ups need email sending on for Laila; otherwise they are skipped and the reason is counted.
  - Limits: the working days and hours (`FOLLOW_UP_DAYS`, `FOLLOW_UP_HOURS`, Sunday–Thursday 9–18 by default), and at most 10 per pass.
  - **After `max` follow-ups without a reply:** a notification (`lead.no_reply`, sent once per last message), and the lead's next step becomes *"call or close it"* for today.
  - **When a follow-up is sent:** the next date is `after_days` later, and the note says an automatic follow-up will be written.
- **Screens:**
  - an **Automatic follow-ups** section in Laila's *Sending messages* card: on/off, days, number, how many are due, and a warning when email sending is off;
  - a **scheduled follow-up** badge on messages;
  - Arabic and English texts, and the `lead.no_reply` notification.

## Tests executed

| Check | Result |
|---|---|
| Backend (pytest) | **473 passed** (+2). |
| What the backend tests cover | Permissions (viewer 403, an employee without follow-ups 422); off by default; the setting kept when email sending changes. It asks for WhatsApp while email is off, and email once it is on; nothing twice; nothing on Friday. Leads reached by hand or already responded are left alone; the one with 2 follow-ups gets the CEO notified once. The follow-up is written and sent the usual way, and the next date is 3 days later. The work-hours settings are checked and validated. |
| Migration 0035 | up, down, up; `alembic check` clean |
| `tsc`, `eslint`, `npm run build` | clean |
| Browser e2e51 (new) | **11/11**. Turned on from Laila's page (2 due; only WhatsApp while email is off). The worker asked for it by itself in 2 s and Laila wrote it, on WhatsApp like the last message, with the earlier message in front of her. It is marked on the Messages page. No third follow-up; the "didn't reply" notification; the lead says "call or close it". Phone size; no page errors. |
| Regression | e2e47 14/14, e2e49 15/15, e2e50 15/15 |

## Known issues

- Follow-ups are for leads (Laila). Payment reminders by Mona on a schedule could come later.
- Without inbox reading (15.2) turned on, a reply by email isn't noticed unless the CEO moves the lead to *responded*; a WhatsApp reply never is. Move the lead yourself when someone answers on WhatsApp.
