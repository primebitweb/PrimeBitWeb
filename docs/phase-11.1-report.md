# Phase 11.1 report — Finance automations

Date: 2026-12-30 · Branch: `phase-11/finance-automations` (from `phase-10/finance-reports`, PR #30)

## Objective

Phase 11 (integrations and automation) is done in parts:
1. **11.1 finance automations** — this report;
2. 11.2 email;
3. 11.3 external connections.

In 11.1 the system follows up money by itself:
- it tells the CEO when invoices are overdue or due, or when quotations are about to expire or have expired;
- it drafts each month's invoices for monthly plans.

All of this is done **by the platform, without AI, so it uses no tokens**. It runs on the existing workflow engine.

## Decisions (sensible defaults)

- **No AI.** These are plain data checks. Writing them with a model would cost tokens and add no value (the CEO's token rule).
- **Daily money watch.** Runs every day at 09:00. It reports:
  - overdue invoices, which are repeated daily until they are paid or cancelled;
  - invoices due in the next 3 days;
  - sent quotations expiring in the next 3 days;
  - quotations that expired **yesterday**, reported once only.

  The CEO gets **one** notice, and only when there is something to follow up.
- **Monthly plan invoices.** Runs on the 1st at 09:30.
  - A *plan* is an invoice issued last month whose lines are **all monthly** (care, SEO…). Each plan gets one **draft** for this month: same lines, a new date, the same payment term.
  - **Drafts only.** Nothing is issued or sent; the CEO reviews and issues them.
  - A plan is copied once per month, even if that copy was cancelled. Running the workflow again never makes a second draft.
- **Monthly schedule.** Workflows can now run "every month on day N at HH:MM". The day is 1–28, so every month has it.
- **Off by default.** Both workflows are switched off; the CEO turns them on.
  - Turning them on needs `invoices.read` or `invoices.manage`, and the run acts for the person who turned it on.
  - A missed time is not caught up (existing engine rule).
- **Arabic notices** keep codes, names and amounts in their right order, using invisible direction marks.

## Implemented

- **Migration `0021`:**
  - `workflows.trigger_monthday` and `monthly` allowed in `trigger`;
  - `invoices.repeats_invoice_id`.
- **Workflow steps** `finance_check` (setting: `due_days`, 1–30) and `monthly_invoices`, in `app/workflows/finance.py`. They check the owner's permission.
- **Built-in workflows** `finance-watch` and `monthly-invoices` (seeded off). The notice is sent only when needed (`when`).
- **API:** `PATCH /workflows/{key}` takes `trigger: monthly` and `trigger_monthday`. Turning the finance workflows on checks the invoice permissions.
- **Screens:**
  - "Every month" with the day in the schedule editor;
  - schedule text such as "Every month on day 1 at 09:30";
  - step descriptions;
  - run results: the money report, or the drafts made with a link to the invoices.
- **Audit:** each draft is recorded as `invoice.created` by "workflow: monthly invoices".

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 387 tests (3 new, plus monthly slots added to the schedule test) | PASS 387/387 |
| 2 | Monthly slots: before and after the time on the 1st, the next month, the new year, day 28 in February | PASS |
| 3 | Money watch run: 1 overdue (6,500 EGP), 1 due soon, 1 quotation expiring, 1 expired yesterday. Paid and draft invoices ignored. English and Arabic report, one notice, no AI task. With nothing to report: the notice step is skipped and no notice is sent | PASS |
| 4 | Monthly invoices: 2 plans out of 5 invoices (a mixed one-time + monthly invoice and a draft are not plans), 2 drafts (8,500 EGP), same lines and term, audited. A second run makes nothing and sends no notice | PASS |
| 5 | Monthly schedule: the day is required and must be 1–28; turned on with a next run; someone with workflow rights but no invoice rights can't turn the money watch on (403) | PASS |
| 6 | ESLint, `tsc`, `next build` | PASS |
| 7 | Browser, 13 checks: new workflows listed with the monthly text; schedule saved (day 5, 10:00); steps say "drafts only"; money watch run → overdue invoice in the report with amounts in order, one notice, no AI task; monthly run → 1 draft, shown on the invoices page; second run → nothing new, no notice; switch on; no page errors | PASS 13/13 |
| 8 | Upgrade from `main` (0020) with an enabled daily brief → 0021: the 2 new workflows are added switched off (monthly on day 1), the enabled workflow is kept, `test.ps1` "All checks passed" | PASS |

## Known issues

- **Notices are in the app only.** They go to the CEO's email in 11.2.
- **A plan is recognised only when all its lines are monthly.** An invoice that mixes a one-time item and a monthly plan isn't copied: invoice monthly plans on their own.
- **Yearly plans are not handled yet.** Only monthly plans are drafted.
- **The engine runs inside the API.** If the PC is off at 09:00 the check waits for the next day, and a missed 1st-of-month waits for the next month (no catch-up). **Run now** on the workflow page covers a missed run.
