# Phase 13.1 report — Finding new leads in public data

## Objective

The CEO wanted new leads found by country, city and industry, in more than one way:
- businesses with no website;
- businesses whose website needs work;
- companies to partner with.

Before building, the data source was researched and chosen with him: **Overture Maps places**. It is free, openly licensed (CDLA Permissive 2.0 / Apache 2.0), can be stored, has no personal data, and includes websites, phones and social pages. Google Places was not chosen: it costs money and its terms do not allow keeping the data.

## Implemented

**Migration 0031**
- `lead_campaigns`: goal, city box, industries, filters, limits, the background job and its results.
- `leads.campaign_id`, plus `leads.external_ref`, unique so the same place is never imported twice.
- New source `public_data`.

**Reading the data and building leads (`app/core/lead_finder.py`)**
- **Reading:** DuckDB (new dependency `duckdb==2.0.1`) reads only the city box from Overture's public files. The latest release comes from Overture's STAC catalog, and each city is kept in `data/overture`.
- **Goals:**
  - *no website* — a social page only counts as no website;
  - *improve website* — each new lead's website is read by the Phase 11b.2 analysis and rescored from what was measured;
  - *partners* — marketing and advertising agencies, software and IT companies, design / print / photo studios.
- **Presets:** 10 cities (6 in Egypt, 4 in Saudi Arabia) and 10 customer industries.
- **Scan → preview → import:**
  - phones are normalised to E.164 by country;
  - places already found, duplicates of existing leads (phone, email, website) and do-not-contact ones are left out;
  - limits apply per import, per campaign and per day (`LEADS_DAILY_IMPORT_LIMIT`);
  - imports stop during the emergency stop;
  - one job runs at a time, in the background, and a failure is saved on the campaign;
  - a notification is sent when a scan or an import ends.
- **Each imported lead gets:**
  - source "Public data";
  - a score from fixed rules per goal (`docs/lead-scoring.md`) and its priority;
  - the service and next step for its goal;
  - the source credited in its notes;
  - its industry, city and country, with the currency matching the country.

**API (`/lead-campaigns`)**
- options, list, create, detail, change, delete;
- scan, preview and import.
- Permissions: `leads.read` to view, `leads.manage` for the rest. Everything is audited.

**`scripts/leads-pilot.ps1` / `python -m app.cli leads-pilot`**
- A dry run that counts one city's businesses per industry and partner type. It changes nothing.

**Web**
- **Leads → Find leads** (also in the sidebar).
- **New campaign form:** three goal cards, city, industry or partner chips, filters and limits.
- **Campaign page:**
  - scan, preview and add, with the job's progress;
  - the counts tables;
  - the preview, with why places were left out and the limits;
  - the leads found;
  - pause and delete.
- The sidebar now highlights the most specific item.

**Other**
- `save_analysis` was taken out of the lead analysis endpoint, so campaigns reuse it.
- Docs: setup 3z, security, database, architecture, frontend, lead scoring, roadmap (13.2 rewritten from the CEO's request about employees sending messages by their job), README.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 450 passed (new `test_lead_campaigns.py`: 5, with an Overture-shaped GeoParquet file) |
| Browser 13.1 (14 checks) | 14/14 |
| Migration 0030 → 0031, down / up, `alembic check` | clean |
| Upgrade check: copy at 0030 → `pip install -r requirements.txt` (as setup.ps1) + `db-init.ps1` + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

The unit tests cover:
- options and validation;
- scan counts: closed places and places outside the box are left out;
- the preview, including a do-not-contact place left out;
- the import's fields and score;
- nothing imported twice;
- the improve-website analysis;
- partners;
- pause, limits, a reading failure saved on the campaign, the busy rule, and delete keeping the leads;
- the release lookup and the pilot command.

The 14 browser checks cover:
- opening the page and the 10 cities;
- creating a campaign;
- the scan tables for industries and partners;
- that scanning adds nothing;
- the preview and why a place was left out;
- the import;
- the lead's source;
- the improve-website campaign reading the site;
- the phone layout;
- no page errors.

## Known issues

- **Not run against the real Overture files from here.** This workspace cannot reach Overture's servers, so the reading was tested with a local file in Overture's format. The first real run is `scripts\leads-pilot.ps1` on the CEO's PC. If Overture's column names have changed, that run will show the error.
- **City boxes are approximate rectangles,** so neighbouring areas can be included.
- **Industry groups match Overture's category words.** The scan lists the most common other categories so the groups can be tuned.
- **Overture's coverage in Egypt and Saudi Arabia is unknown until the pilot.** If it is thin, a second source can be added later.

## Next phase

13.2: messages to leads and clients, by each employee's job:
- Laila: outreach and follow-ups;
- Hassan: support replies;
- Mona: payment reminders;
- Karim: delivery messages.

Each message is sent after the CEO's approval, or automatically within limits for an employee he allows.
