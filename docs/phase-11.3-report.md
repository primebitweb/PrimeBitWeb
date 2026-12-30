# Phase 11.3 report — Quotations and invoices by email

Date: 2026-12-30 · Branch: `phase-11/documents-by-email` (from `main` after PRs #32 and #33)

## Objective

Send a quotation or an invoice to the client by email from its page, written in the client's language, and only after the CEO confirms.

This branch also carries two changes that missed PR #33 because it was merged before they were pushed:
- the **grouped sidebar**;
- the **email anti-spam fixes**: Date and Auto-Submitted headers, no `localhost` links, a natural test email.

## Decisions (sensible defaults)

**Approval**
- Contacting a client needs approval. Here the approval is **pressing "Send now" in the send dialog**. The API refuses a send without `confirm: true`.
- AI employees still can't send anything to clients.

**The email**
- The **document is written into the email itself**: HTML with inline styles, which works in Gmail and Outlook, plus a plain-text version.
- It uses the document's language, right-to-left for Arabic.
- It contains the company header, customer, lines, totals, the "then … per month" line, notes and terms.
- An invoice also shows how to pay, what was paid and the balance.
- Above the document there is a **short message the CEO can edit**. It is pre-written in the document's language with the contact's name, the code, the validity or due date and the amount due, and signed with the CEO's name.

**Addresses**
- To: the customer's email.
- CC: up to 5 addresses.
- **A hidden copy (Bcc) goes to the sender**. This is on by default.
- Reply-To: `COMPANY_EMAIL`, when it is set.
- Client emails don't carry `Auto-Submitted`, because they are personal business emails.

**Sending**
- Emails are **sent right away**, not queued, so the dialog says whether the email really went.
- A failure shows the mail error, with the same clear messages as the test email, and **changes nothing**.
- **A draft quotation becomes "sent" only after a successful send.** A sent quotation can be sent again, as a reminder. An accepted, rejected or cancelled one can't.
- Only **issued** invoices can be sent.
- Nothing is sent during the emergency stop.

**No PDF attachment yet.** Making an Arabic PDF on the server needs heavy tools (Chromium, or WeasyPrint with GTK on Windows). Since the full document is in the email, the CEO can still attach the PDF from Print / PDF when a client asks for a file. The options are in Known issues.

## Implemented

- **Migration `0023`:**
  - email kinds `quotation` and `invoice`;
  - `cc`, `entity_type` and `entity_id` on `email_messages`.
- **`send()`** supports CC, BCC and Reply-To.
- **`app/core/documents_email.py`:** the default subject and message, and the HTML and text rendering of the document.
- **`app/api/v1/document_email.py`:**
  - `GET …/email-draft` and `POST …/email` for quotations and invoices;
  - the confirmation, emergency-stop and status checks;
  - audit and history.
- **Detail responses** include the document's `emails` history.
- **Screens:**
  - a **Send by email** button and dialog: addresses, subject, message, copy to me, reply-to, a preview in a sandboxed frame, an explanation of the confirmation, and a warning when email isn't set up;
  - a sent notice;
  - a "Sent by email" history;
  - activity entries;
  - text areas now grow to their rows (quotation and invoice forms too).

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 396 tests (3 new, against a fake SMTP server that also records the envelope recipients) | PASS 396/396 |
| 2 | Quotation: draft defaults (address, Arabic subject and message with the contact's name, RTL HTML with lines, total and "then … per month", reply-to). Without `confirm` nothing is sent (422). Sent with To, CC and a hidden copy: the Bcc header is absent but the copy reaches its recipient; Reply-To set; no Auto-Submitted; the edited message and terms are in the HTML; the text version has the lines and total. The draft becomes sent; history and audit. Sending again works; an accepted quotation can't be sent | PASS |
| 3 | Failures: wrong password → 502 `auth_failed`, the quotation stays a draft and the failure is recorded; emergency stop → 409; a bad address or more than 5 CC → 422; the viewer gets 403; an empty quotation can't be sent | PASS |
| 4 | Invoice: a draft can't be sent; once issued with a partial payment, the message says 2,000 SAR due, and the HTML shows how to pay and the balance. Sent, audited and kept in history | PASS |
| 5 | ESLint, `tsc`, `next build` | PASS |
| 6 | Browser, 14 checks with a fake mail server: To is the lead's email; Arabic message with the code; the confirmation is explained; the preview shows the document; nothing is sent before pressing; sent with CC and the copy notice; the draft becomes sent; the client receives it; history on the quotation; a draft invoice has no send button; issued invoice sent; history on the invoice; activity log; no page errors | PASS 14/14 |
| 7 | Upgrade from `main` (0022) with existing emails → 0023: emails kept, `test.ps1` "All checks passed" | PASS |

## Known issues

- **No PDF attachment.** The options:
  - (a) keep the document in the email, as now;
  - (b) add Chromium or Playwright on the server to print the same page to PDF (about 150 MB on Windows);
  - (c) send a link to a public page of the document, once the system is online (11.4).
- **Deliverability to clients** depends on the sending address. A Gmail address works. An address on the company's own domain, with SPF, DKIM and DMARC, is trusted more by clients' inboxes.
- **No automatic reminders to clients.** Overdue reminders go to the CEO (11.1). Sending them to clients automatically would need an approval flow, so it is left for later.
