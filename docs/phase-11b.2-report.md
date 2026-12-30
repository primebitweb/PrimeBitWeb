# Phase 11b.2 report — Website analysis for leads

## Objective

Analyse a lead's public website and keep verified facts apart from AI opinions, as the vision asks: measured facts become *verified* findings with their source, a suggested score follows fixed rules, and Omar's opinions are saved only as *AI assessment*.

## Implemented

- `app/core/lead_analysis.py`: reuses the safe website reader (Phase 9.3/9.4). It checks HTTPS and the http→https redirect, the platform (WordPress / WooCommerce and their versions, visible plugins, Shopify / Salla / Zid / Wix / Squarespace), shop and cart pages, home-page speed, HTML size, render-blocking scripts and non-lazy images, meta viewport, SEO basics, images without alt, mixed content, missing security headers, server version, footer © year, public contact channels and analytics. Each result is a verified finding (Arabic or English, in the reader's language) with its page. A site that does not open is recorded as a fact.
- Suggested score from fixed rules (`docs/lead-scoring.md`, maximum 90). The webcheck parser now also reads the footer © year.
- Migration 0026: `leads.analysis`, `leads.analyzed_at`, `lead_findings.check_key` (unique per lead), so re-running replaces automatic findings and keeps people's.
- API:
  - `POST /leads/{id}/analyze`: `leads.manage`; at most every 10 minutes per lead; needs a website; refused for do-not-contact domains; audited.
  - `POST /leads/{id}/findings/from-research`: Omar's latest research summary and opportunities become *AI assessment* findings with his name, read from the stored report with no AI call; running it again adds nothing new.
- Lead page:
  - **Website analysis** card with the last result at a glance and the suggested score.
  - **Fill from the website analysis** in the score card.
  - "Automatic" tag on measured findings, and the **Save Omar's opinions** button.
- Docs: lead-scoring (new), setup 3t, security, database, frontend, roadmap.

No new dependency. Nothing uses AI tokens.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 421 passed (new `test_lead_analysis.py`: 6, using a local test website) |
| Browser (10 checks): run the analysis, summary, suggested 90, verified automatic findings, fill the score from the analysis, "try later" within 10 minutes, Omar button without research, phone layout, no page errors | 10/10 |
| Migration 0025 → 0026 up / down / up, `alembic check` | clean |
| Upgrade check: copy at 0025 with a manual finding → `db-init.ps1` + `test.ps1` | "All checks passed"; the manual finding kept |
| `tsc`, `eslint`, `next build` | clean |

## Known issues

- The reading sees what a visitor's browser receives without running scripts. Sites built fully in JavaScript, or behind bot protection (Cloudflare challenge), may show little or not open; that is recorded as it is.
- Speed is the home page's answer time and HTML size from the CEO's PC, not a full Lighthouse test.
- WordPress and plugin versions are recorded as seen; whether a version is outdated is not judged here (no invented "outdated" claims).

## Next phase

11b.3: finding new leads from permitted public sources, by country, city and industry, with campaigns and limits. The source provider must be chosen with the CEO first; options, costs and terms will be researched and presented before building.
