# Phase 10.2 report — Quotations

Date: 2026-12-29 · Branch: `phase-10/quotations` (from `phase-10/services-catalog`, PR #27)

## Objective

Write price offers for leads and clients from the catalog, print them or save them as PDF, and follow them to accepted or rejected. A Sales Manager draft can become a quotation without retyping it.

## Decisions (sensible defaults)

- **Sending:**
  - The platform never sends a quotation. **Mark as sent** records that the CEO sent it himself.
  - AI employees still can't send proposals: `proposal.send` stays an approval request.
- **Prices:**
  - Catalog lines copy the name and the price in the quotation's currency, so later catalog changes don't touch a quotation.
  - Lines can also be typed.
  - Totals are computed by the server:
    1. subtotal = Σ qty × price;
    2. − discount (percent or amount ≤ subtotal);
    3. \+ tax on the rest (rounded half-up to cents).
- **Monthly / yearly lines** (e.g. Care) count in the first payment. They are also summed alone for the "then 350 SAR per month" line.
- **Status flow:**
  - draft → sent → accepted / rejected; draft or sent → cancelled.
  - Only a draft can be edited or deleted. A sent quotation stays as the client received it; **Make a copy** to revise it.
  - "Expired" is shown when a sent quotation passes its validity date (no background job).
- **Defaults:**
  - validity 14 days;
  - currency = the lead's (or EGP for a client);
  - language = the client's preferred language (Arabic for a lead);
  - payment terms 50/30/20 + exclusions, in the quotation's language, editable.
- **Company details on the print:** from `.env` (`COMPANY_NAME`, `COMPANY_WEBSITE`, …), defaulting to PrimeBitWeb and primebitweb.github.io.
- **From a Sales Manager draft:**
  - The lead is the task's lead and the currency is the lead's.
  - The lines are the SRV- codes the draft names, priced from the catalog. Amounts written by the AI are ignored.
  - Warnings are shown for a code not in the catalog or a service with no price in the currency (line added at 0).

## Implemented

**Data** (migration `0019`):
- `quotations`: QUO-0001 codes. Customer copied (name, contact, email, phone), currency, language, status, dates, discount, tax, computed totals, notes, terms, sent/decided times, source AI task.
- `quotation_items`: catalog link and code, name, description, billing, qty, unit price, line total.

**Permissions** (30): `quotations.read` (CEO, viewer) and `quotations.manage` (CEO).

**API** (`/api/v1/quotations`): list (search by title, customer or code; filters by status, open or expired, client, lead), detail, create, update, status, duplicate, delete, from-task.

**Audit:** `quotation.created`, `updated`, `sent`, `accepted`, `rejected`, `cancelled`, `duplicated`, `deleted`.

**Screens:**
- Quotations list, new or edit form with a live preview, and the document view with print / PDF.
- Status actions, copy and delete.
- A "Quotations" card on lead and client pages, and **Make a quotation** under Laila's quotation or proposal drafts.
- Activity filter and dashboard "coming" list (10.3, 10.4).
- Arabic and English. The document follows its own language, whatever the screen's.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 380 tests (5 new for quotations; counts, tables and routes updated) | PASS 380/380 |
| 2 | Catalog lines (Arabic name, includes as description, SAR price from the lead's currency), typed line, 10% discount + 15% tax with half-up rounding (7,200.50 → 7,452.52), monthly sum, defaults (14 days, Arabic terms), client → English + EGP, viewer read-only | PASS |
| 3 | Refused: no customer, both, unknown customer, no price in currency, unknown service, line without name or price, discount above subtotal or 100%, validity before date, bad currency, tax over 100, negative or 3-decimal price, zero quantity | PASS |
| 4 | Edit draft (lines replace, currency change needs lines, switch to a client), sent needs a priced line, sent → locked (409 edit and delete), no going back to draft, copy, accepted, no second decision, delete draft, audit trail | PASS |
| 5 | List: newest first, open, draft, expired, search by title, customer and code, by lead and client | PASS |
| 6 | From a Sales Manager draft: lead, SAR, Arabic; 3 named services → lines; the AI's 99,999 ignored; total 5,850; warnings for SRV-9999 and a missing SAR price; English draft with no codes → empty draft + warning; bad draft or task → 404 | PASS |
| 7 | ESLint, `tsc`, `next build` | PASS |
| 8 | Browser, 23 checks: dashboard; empty list; new for a SAR lead (currency follows, catalog price 5,500, numbers-only price, live preview 6,345); saved document and platform total; then 350 per month; print hides the app and shows only the document (A4 PDF rendered); edit (no discount → 7,050, terms editable); mark sent → locked; copy and delete copy; accept; filter; lead page card; Laila's draft → quotation 5,850 with warnings; activity log; document stays Arabic on an English screen; mobile 390 px without overflow; viewer can only print; no page errors | PASS 23/23 |
| 9 | Upgrade from 10.1 (0018) with data (15 services) → 0019: +2 permissions (30), services kept, AI employees match their defaults, `test.ps1` "All checks passed" | PASS |

## Known issues

- **Marking a quotation sent doesn't move the lead's stage to "proposal"** and accepting doesn't make it "won". That stays a manual step on the lead page, to avoid hidden changes. It can be automated later if wanted.
- A quotation isn't an invoice. Invoices and payments come in 10.3, which can start from an accepted quotation.
- The company logo isn't printed yet (name and contact details only).
- Laila still doesn't know the discount rules from the pricing guide, so her discounts stay flagged for review.
