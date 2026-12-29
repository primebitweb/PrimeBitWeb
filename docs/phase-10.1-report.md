# Phase 10.1 report — Services & packages catalog

Date: 2026-12-29 · Branch: `phase-10/services-catalog` (from `main` after Phase 9)

## Objective

Phase 10 builds the remaining business modules one at a time:
1. **10.1 services catalog**;
2. 10.2 quotations;
3. 10.3 invoices and payments;
4. 10.4 financial reports.

The dashboard already promised "Quotations and proposals" and "Finance & reports".

10.1 comes first because quotations need it, and because Laila had no real prices: she wrote [PRICE] or used the lead's estimated value.

## Implemented

**Data** (migration `0018`):
- `services`:
  - code SRV-0001;
  - name in English and Arabic (unique, case ignored);
  - type, and pricing (fixed / starting from / per hour / per month / per year);
  - descriptions, "includes" list, delivery days;
  - shown or hidden, and an order.
- `service_prices`: one price per currency, greater than 0, NUMERIC(14,2).

**Permissions** (28 in total):
- `services.read`: CEO and viewer;
- `services.manage`: CEO.

**API** (`/api/v1/services`):
- search (English and Arabic names and descriptions), filters by type, shown/hidden and currency;
- create; update, where the prices list replaces the previous one;
- hide/show; delete.

Validation:
- one price per currency, a known currency, at most 2 decimals, an amount above 0;
- known type and pricing, delivery 1–365 days, at most 20 "includes" lines, no duplicate names.

Audit: `service.created`, `updated`, `hidden`, `shown`, `deleted`, with old → new values (prices included).

**Laila uses real prices.**
- New tool `services.catalog`: active services with prices, pricing type, delivery and includes.
- She reads it for a lead strategy or a question. It isn't read for a pipeline review, to save tokens.
- Her instructions now say to quote only catalog prices (in the lead's currency), name the package, and otherwise write [PRICE].
- Catalog prices count as known amounts, so they aren't flagged.
- `0018` gives her the tool if her tools were still the 9.2 defaults. Otherwise her "Default settings" card shows it missing.

**Screens.**
- `/services`: cards with prices in every currency. "Starting from" comes before the price; per month, year or hour comes after it.
- Search and filters.
- An add/edit dialog: prices are numbers only, one per currency, and a currency can be added or removed.
- Hide/Show, and Delete with a confirmation that suggests hiding instead.
- A sidebar entry, a "Services" filter in the activity log, and the dashboard's "coming" list updated (10.2, 10.3, 10.4).
- Arabic and English.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 373 tests (3 new for the catalog, 1 for Laila's prices; counts, tables, routes and Laila's defaults updated) | PASS 373/373 |
| 2 | Create (spaces cleaned, empty "includes" dropped, prices with 2 decimals), list order (hidden last), filters (shown, hidden, currency, type, Arabic and English search), detail, viewer can read | PASS |
| 3 | Refused: duplicate name (case ignored), two prices in one currency, amount 0, unknown currency, 3 decimals, unknown type or pricing, 0 delivery days, blank name, 21 "includes", bad id | PASS |
| 4 | Prices replaced (SAR removed, USD added), hide, empty name refused, viewer 403 on add/change/delete, delete; audit created → updated (old/new prices) → hidden → deleted | PASS |
| 5 | Laila: a lead strategy reads `lead.detail` + `services.catalog`; **12,500 from the catalog is not flagged**; a pipeline review does not read the catalog | PASS |
| 6 | ESLint, `tsc`, `next build` | PASS |
| 7 | Browser, 14 checks: dashboard list; empty state; amount keeps numbers only ("45,000abc" → 45000); add with EGP + SAR, includes and delivery; card and prices; edit (new price, SAR removed); hide → Hidden filter; duplicate name refused; delete; activity log entries; viewer read-only; English; 390 px; no page errors | PASS 14/14 |
| 8 | Upgrade from `main` (Phase 9, 0017) with data → 0018: +2 permissions (28), Laila gets `services.catalog`, data kept, `agents-defaults.ps1` all match; `test.ps1` "All checks passed" | PASS |

## Known issues

- **To try on the CEO's PC:** add the real packages and prices, then ask Laila for a lead strategy.
- Prices are per currency, not per country. One currency per market is enough for now (EGP Egypt, SAR KSA).
- Deleting a service is allowed while nothing uses it. When quotations exist (10.2), a quotation keeps its own copy of names and prices.
- Next: **10.2 Quotations**:
  - for a client or lead, with lines from the catalog, discount and tax, and printing;
  - sending needs approval (`proposal.send`);
  - Laila's drafts can become a quotation.
