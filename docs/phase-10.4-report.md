# Phase 10.4 report — Financial reports

Date: 2026-12-29 · Branch: `phase-10/finance-reports` (from `main` after PR #29)

## Objective

One page that tells the CEO where the money stands for a period: what came in, what was billed, what is still owed and overdue, how quotations end, what sells, and how clients pay. This closes Phase 10.

## Decisions (sensible defaults)

- **Per currency, never converted.** EGP, SAR and USD are shown separately, so every figure is real money. There is no exchange-rate guess.
- **Definitions** (also printed on the page):
  - **Collected:** payments by their payment date.
  - **Invoiced:** issued invoices by their invoice date. Cancelled invoices and drafts are excluded.
  - **Still owed** and **overdue:** as of today, whatever the period.
  - **Quotations:** quotations by their date. Win rate = accepted ÷ (accepted + rejected).
  - **Services sold:** the lines of quotations accepted in the period. Invoice stages are one line each, so they can't show services.
- **Period.** The default is the last 12 whole months up to today. Presets: this month, last 3 months, this year, last 12 months, or custom dates. A period can be at most 3 years.
- **Who owes most.** Overdue amounts come first, then the largest balances. Up to 10 customers are shown, per currency.
- **Permission and AI.** A new read-only permission, `finance.reports`, is given to the CEO and the viewer. No migration is needed: `db-init` adds it. No AI employee reads money data yet.

## Implemented

**API.** `GET /api/v1/reports/finance?from=&to=` returns:
- the period and every month in it;
- per-currency totals: collected, invoiced, owed and overdue;
- collected and invoiced per month;
- who owes the most;
- quotations by status, with the win rate and the accepted value;
- the top services sold;
- payment methods.

**Page (`/reports`).**
- Period buttons and custom dates.
- A currency switch.
- Four tiles: collected, invoiced, still owed today, overdue today.
- A chart of money collected per month:
  - one series, thin bars with a 2px gap and 4px rounded tops on a shared baseline;
  - a tooltip on hover with collected and invoiced;
  - a "Show as a table" view.
- Who owes the most, with links to the client or lead.
- Quotation tiles: written, accepted, rejected and win rate, plus the accepted value.
- Services sold and payment methods.
- **Print / PDF**, always on white.
- Arabic and English.

**Dashboard.** The "coming" list now shows 11, 11b and 12, because Phase 10 is done.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 384 tests (1 new; counts and routes updated) | PASS 384/384 |
| 2 | Report with real API data. Two currencies. SAR: collected 1,000, invoiced 2,925, owed 1,925, overdue 0. EGP: last month's payment and invoice by month, owed and overdue 2,500. Cancelled and draft invoices excluded. Who owes: the overdue EGP client first. Quotations: 3 written, win rate 50%, accepted 5,850 SAR. Services: Business 5,500 and Care 350. Methods: InstaPay SAR and cash EGP. Period "this month". Invalid period and periods over 3 years refused. Viewer allowed | PASS |
| 3 | ESLint, `tsc`, `next build` | PASS |
| 4 | Browser, 18 checks: empty period message; currency switch; EGP tiles; 12 bars, last month = 500; tooltip shows collected and invoiced; SAR tiles; overdue customer first; win rate; services; payment methods; "this month" gives 1 bar; invalid dates explained on the page; dark theme prints white and only the report (PDF); dashboard lists the next phases; mobile 390 px without overflow (after a fix: the chart widened the page); viewer sees the report; no page errors | PASS 18/18 |
| 5 | Upgrade from `main` (0020) with data: `db-init` adds `finance.reports` (33 permissions), data kept, `test.ps1` "All checks passed" | PASS |

## Known issues

- **No exchange rate.** Total income across currencies isn't shown in one number. That is by design.
- **The chart shows money collected only.** Invoiced per month is in the tooltip and in the table. One measure per chart keeps one axis.
- **Nour doesn't read money data yet.** The Executive Assistant's daily brief doesn't include owed or overdue amounts. This could be added later as a read-only tool, after approval.
- **No export.** There is no CSV or Excel export yet, only Print / PDF.
