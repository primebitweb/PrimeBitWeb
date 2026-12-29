# Phase 10.3 report — Invoices and payments

Date: 2026-12-29 · Branch: `phase-10/invoices` (from `main` after PR #28)

## Objective

Bill clients from accepted quotations (in full or in payment stages), record the money that arrives, and always know what is still owed and what is overdue.

## Decisions (sensible defaults)

- **Internal records.** Invoices are not official e-invoices (Egypt ETA / ZATCA). The platform never sends an invoice and never takes money: a person issues, prints or saves it as PDF, sends it, and records payments after the money arrives.
- **Invoicing a quotation.** Only an accepted quotation can be invoiced:
  - **100%** copies its lines, discount and tax.
  - **A stage** (50 / 30 / 20 or any %) makes one line, "Payment of 50% of quotation QUO-…", for that share before tax, with the quotation's tax rate.
  - The stages of one quotation can't pass 100%; a cancelled invoice frees its share.
  - The **last stage takes exactly what is left**, so the stages add up to the quotation to the cent.
- **Status flow.**
  - draft → issued (locked) → cancelled (only while no payment is recorded).
  - Payment state is computed: unpaid / partly paid / paid. **Overdue** = issued, not fully paid, and past the due date. No background job is needed.
- **Payments.**
  - Only on issued invoices, never more than the balance, never dated in the future.
  - Methods: bank transfer, InstaPay, Vodafone Cash, cash, card, PayPal, cheque, other.
  - A payment recorded by mistake can be removed, and the removal is audited.
  - The amount paid is recomputed from the payments, with the invoice row locked.
- **Defaults.** The due date is 7 days after the invoice date. A payment note is added in the invoice's language. `COMPANY_PAYMENT_INFO` in `.env` is printed under "How to pay".
- **Monthly plans.** **Make a copy** of an issued invoice gives next month's draft, without the quotation link.

## Implemented

**Data** (migration `0020`):
- `invoices`: INV-0001 codes; customer copied; quotation link and share; currency, language and status; invoice and due dates; discount and tax; computed totals and amount paid. Checks: paid stays between 0 and the total, the due date is on or after the invoice date, the share is in (0, 100].
- `invoice_items`: the invoice's lines.
- `payments`: amount, date, method, reference and note. `RESTRICT` on the invoice, so an invoice with payments can't be deleted.

**Permissions** (32 in total): `invoices.read` for the CEO and the viewer; `invoices.manage` for the CEO.

**API** (`/api/v1/invoices`):
- list with search and filters (open, unpaid, partly paid, paid, overdue, draft, cancelled, client, lead, quotation), plus **owed** and **overdue** per currency;
- detail;
- create, change and delete a draft;
- from-quotation, issue, cancel, duplicate;
- record and remove payments.

The quotation detail now shows `invoiced_percent`.

**Audit:** `invoice.created`, `updated`, `issued`, `cancelled`, `duplicated`, `deleted`; `payment.recorded` and `payment.deleted`, with amount, method, reference and balance.

**Screens.**
- Invoices list: "still owed" and "overdue" per currency, filters, status badges.
- **Invoice this quotation** panel on accepted quotations: full amount, the stages that still fit, any %, and how much is already invoiced.
- Invoice editor: the quotation editor, with a due date instead of a validity date.
- Invoice page:
  - total, paid and left;
  - issue, record a payment, payments list with remove, copy, cancel, delete;
  - a printable invoice with paid and balance, a "Paid" or "Cancelled" stamp, and "How to pay".
- Lead and client pages: an "Invoices" card.
- Activity log filters: invoices, payments.
- Dashboard "coming" list: now only 10.4.
- Arabic and English.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 383 tests (3 new for invoices; counts, tables and routes updated) | PASS 383/383 |
| 2 | Full invoice from an accepted quotation: lines, discount, 15% tax, total = the quotation's (5,750 SAR), 7-day due date, payment info. Before issuing: no payments, edits allowed. After issuing: locked. Payments: partial (2,875), overpay refused by 0.01, future date, zero amount and unknown method refused, cancel refused while paid, fully paid. A removed payment goes back to partial. Viewer can read but not pay. Audit entries | PASS |
| 3 | Stages with a 3% discount and 14% tax: 50% = 2,837.25 + 397.22 tax (half-up); 30% = 1,702.35; 25% and 100% refused (over-invoiced); a cancelled stage frees its share; the last 20% = 1,134.90, so the stages add up to 5,674.50; 1% more refused; `invoiced_percent` = 100. A draft quotation can't be invoiced; 0% and 100.5% are refused | PASS |
| 4 | Hand-written invoice for an English client (EGP, English note), issue, copy (draft, no quotation link), empty invoice can't be issued, delete draft, due date before invoice date refused, an old unpaid invoice is overdue. Owed / overdue per currency and every filter. Cancelling removes it from overdue; a second cancel is refused | PASS |
| 5 | ESLint, `tsc`, `next build` | PASS |
| 6 | Browser, 28 checks: dashboard; empty list; 50% stage from the quotation (2,925 SAR); issue → unpaid and locked; payment defaults to what is left; overpayment refused; 1,000 via InstaPay → partly paid with 1,925 left on the document; the rest → "Paid" stamp, no cancel; payment removed → partly paid; quotation shows 50% invoiced and no full amount; 30% = 1,755; last 20% = 1,170; no more buttons; hand-written invoice past its due date → overdue; owed per currency and overdue total; overdue filter; cancelled stamp; print shows the invoice only (PDF); lead card lists 3 invoices; activity log; mobile 390 px; viewer read-only; no page errors | PASS 28/28 |
| 7 | Quotations browser test again after sharing the document and editor (23 checks; one dashboard expectation updated because 10.3 left the "coming" list) | PASS |
| 8 | Upgrade from `main` (0019) with an accepted quotation and 15 services → 0020: +2 permissions (32), data kept, AI employees match their defaults, `test.ps1` "All checks passed" | PASS |

## Known issues

- **Not an official e-invoice.** If clients need ETA (Egypt) or ZATCA (KSA) e-invoices, those must still be made in the official systems. Linking to them is a separate project.
- **No automatic monthly invoices.** Use **Make a copy** each month. Automatic monthly invoices could come later as a scheduled workflow.
- **No overdue reminders yet.** Overdue invoices are shown in the list and filter. Notifications and AI follow-up drafts can come with 10.4 reports or later.
- **One currency per invoice.** Totals in different currencies are shown side by side and are never converted.
