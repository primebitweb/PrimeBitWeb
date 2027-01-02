# Phase 15.1 report — WhatsApp messages

**Date:** 2027-01-02 · **Branch:** `phase-15.1/whatsapp` · **Migration:** 0033 · **New packages:** none

## Objective

The CEO asked for this on 2026-12-31. Laila and the other employees write a ready WhatsApp message, and the CEO sends it himself from his phone. There is no WhatsApp API: no account, no key, no cost, and no risk to the number.

## Implemented

- **Migration 0033** (`outbound_messages`):
  - a `channel` column (`email` / `whatsapp`) and a `to_phone` column (E.164);
  - the email address is now optional for WhatsApp;
  - a new status, `ready`, allowed only for WhatsApp;
  - database rules: an email needs an address, a WhatsApp message needs a phone.
- **Writing** (`app/core/messaging.py`):
  - Same kinds and same employees as email.
  - The prompt says it is for WhatsApp: no subject, a short message, the first name at the end.
  - Output schema: `WhatsAppDraft`.
  - When written, the message is `ready` and the CEO gets a notification with sound (`message.ready`).
- **The number:**
  - it must be valid and a mobile number; landlines are refused (`not_mobile`);
  - a number without a country code is read as Egyptian;
  - the do-not-contact list is checked when the message is asked for, when it is written, and when it is marked sent.
- **Sending:**
  - The message has a `https://wa.me/<number>?text=…` link with the text typed in.
  - First messages and follow-ups end with the line "reply «إلغاء»".
  - **I sent it** (`POST /messages/{id}/whatsapp-sent`, needs `approvals.decide`) records the message with the CEO's edits. The lead moves to *contacted*, gets a `whatsapp` activity and a follow-up in 4 days.
  - The email "send" does not apply to WhatsApp, and WhatsApp needs no approval request: the system sends nothing.
- **API:**
  - `channel` on `POST /messages` and `POST /messages/bulk`; the bulk skip reasons are `no_phone`, `not_mobile`, `bad_phone` and `do_not_contact`;
  - a `channel` filter on `GET /messages`;
  - new fields on each message: `to_phone`, `whatsapp_url`, `whatsapp_footer`.
- **Screens:**
  - an Email / WhatsApp choice on every record's messages card;
  - on the message card, an editable text, **Open in WhatsApp** (the link follows your edits), **I sent it ✓** and **Reject**;
  - a **WhatsApp to send** filter on the Messages page;
  - **Laila: write WhatsApp messages to n leads** on a campaign's page, which reports the landlines it skipped.
- **Lead report:** messages sent per channel, WhatsApp messages waiting to be sent, and the same in the weekly summary.

## Tests executed

| Check | Result |
|---|---|
| Backend (pytest) | **467 passed** (+2 WhatsApp flow, +1 database rules) |
| Migration 0033 | up, down, up; `alembic check` clean |
| `tsc`, `eslint`, `npm run build` | clean |
| Browser e2e49 (new) | **15/15**: write on a lead; the link carries the number, the text and the opt-out line; edits follow into the link; WhatsApp opens in a new tab; I sent it; activity and stage on the lead; Arabic notification; campaign (1 mobile written, 1 landline skipped); the filter; phone size; the viewer has no buttons; no page errors |
| Regression | e2e46 14/14, e2e47 14/14 (email messages unchanged), e2e48 14/14 |

## Known issues

- The system doesn't know whether the CEO really pressed send in WhatsApp; **I sent it** is his word, and it is recorded in the audit log.
- Replies on WhatsApp aren't read. When someone replies «إلغاء», the CEO adds the number to do-not-contact by hand.
- Some Egyptian numbers can't be told apart as landline or mobile. Those are allowed, and WhatsApp itself shows when a number has no account.

## Default choices

- WhatsApp writing doesn't need the employee's "Sending messages" setting, because the CEO sends it himself.
- One message of a kind per record at a time, whether by email or WhatsApp.
- At most 50 per campaign click, as for email.
