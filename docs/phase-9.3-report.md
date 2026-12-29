# Phase 9.3 report — AI employee 4 of 5: the Sales Researcher (Omar)

Date: 2026-12-28 · Branch: `phase-9/sales-researcher` (built on `phase-9/sales-manager`, PR #22)

## Objective

Omar researches and qualifies leads from public information, with a source for every fact, and prepares the research for Laila.

**Scope decision.** Omar works on leads that are **already in the platform**. He reads only the public website saved on the lead. Finding *new* businesses (search engines, maps, data providers) is the Lead Generation Center (Phase 11b), which the CEO asked not to start early. Its vision says the provider is chosen when that phase starts, so 9.3 adds no search engine, no API key and no new package.

## Implemented

**Reading a public website safely** (`app/ai/webcheck.py`, standard library only):
- http/https on the standard ports only; addresses with a user name or password are refused.
- **Every resolved address must be public.** Refused: loopback, private ranges, link-local (including cloud metadata 169.254.169.254), carrier-grade NAT, multicast and reserved.
- **The connection goes to the IP that was checked**, with the real name kept for HTTPS, so a second DNS answer can't redirect it.
- Each redirect (at most 3) is checked again.
- `robots.txt` is respected.
- GET only: no cookies, forms or scripts. HTML only; 1.5 MB and 10 s per page.
- At most 4 pages: the home page plus about, contact, shop, services or pricing pages on the same site.
- The pages are turned into a compact description:
  - title, description, language, headings, and the visible text (scripts removed);
  - platform signals: WordPress, WooCommerce, Shopify, Salla, Zid, Wix, Squarespace;
  - HTTPS, mobile set-up, WhatsApp link, analytics, social profiles.

**Tools.**
- `website.check` needs `research.public`; without it, it isn't run.
- `lead.detail` now includes the lead's **latest research in short**: score, summary, opportunities, questions. Laila builds on it without the website being read again.

**Tasks.**
- `lead_research`: one lead, required. Reads `lead.detail` and `website.check`.
- `question`: without a lead, only `leads.pipeline`, with no web reading.

**Report** (`ResearchReport`, accepts loose model output):
- facts, each with a source;
- five criteria (fit, need, budget signals, decision maker, timing), each with a level (strong / some / none / unknown), evidence and source;
- opportunities, and questions for the first call;
- risks and missing data.

**Checks.**
- **The qualification score (0–100) is computed by the platform** from the levels: fit 30, need 30, budget 20, decision maker 10, timing 10. "Some" counts half.
- Sources must be pages that were read, or the lead record. Others are listed as `unknown_sources`, and sources that are missing are counted.
- No external permission: Omar never contacts anyone, and any suggestion he makes is dropped as `not_permitted`.

**Database.** Migration `0016`:
- the kind `lead_research`;
- Omar's tools and permissions (read, drafts, public research), only if nobody had changed him yet.

**Screens.**
- Score, qualification table, facts with sources, opportunities, questions.
- A panel for the website that was read: pages with status and time, platform, HTTPS, mobile, WhatsApp, social, and pages skipped by robots.txt.
- **Only pages that were read become links** (new tab, `noopener noreferrer nofollow`). Other sources are red text with ⚠.
- Arabic and English.

**Setting.** `RESEARCH_MAX_PAGES` (1–6, default 4). `RESEARCH_ALLOW_PRIVATE_HOSTS` exists for tests only.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 360 tests (19 new) | PASS 360/360 |
| 2 | 14 refused addresses: localhost, 127.0.0.1, ::1, 10.x, 192.168.x, 172.16.x, 169.254.169.254, 100.64.x, 0.0.0.0, file:, ftp:, user:pass@, port 8080, a name that doesn't resolve | PASS |
| 3 | Website read: home + about + shop (same site only); `/private/contact` **skipped by robots.txt and never requested**; our user agent on every request; WooCommerce + WordPress, WhatsApp and Facebook found; no viewport and no HTTPS reported; scripts not read; `max_pages=1` respected | PASS |
| 4 | A redirect to 10.0.0.1 is refused; an image is not downloaded; a private "website" gives no pages | PASS |
| 5 | Lead research: tools = lead.detail + website.check; page text reaches the model, but **no email, phone, contact name, robots-blocked page or script text**; score **70** computed; invented source flagged; 3 pages read; suggestion to contact the lead dropped (`not_permitted`) | PASS |
| 6 | Laila's next strategy gets Omar's latest research (task code, score 70, opportunities) and **no web page text** | PASS |
| 7 | Lead without a website; with the real setting, a lead whose website is on this machine is **not read at all** | PASS |
| 8 | Rules: research without a lead, a Laila-only kind → refused, nothing sent; question without a lead reads no website; without `research.public` the website tool is not run | PASS |
| 9 | ESLint, `tsc`, `next build` | PASS |
| 10 | Browser, 13 checks: research needs a lead; score 70; qualification table; **only the 2 pages read are links** (new tab, noopener); the invented source is red text, not a link; website panel (WooCommerce, no HTTPS, not mobile-ready, WhatsApp); 3 pages read and robots respected; first-call questions; Laila's strategy afterwards; English; 390 px; no page errors | PASS 13/13 |
| 11 | Upgrade from 9.2 with data (0015 → 0016): Omar's tools and permissions set, data kept; `test.ps1` "All checks passed" | PASS |

| 12 | **CEO's PC** (2026-12-29): Omar answered from a real model (qwen/qwen3.8-27b) and honestly reported that his data was unavailable (score 0, nothing invented). Cause: his tools and permissions had not been filled, because the database update only fills untouched employees | Found → fixed below |
| 13 | Defaults: **Default settings** card on every employee's page (differences + "Restore the defaults", confirm, audited, status kept; viewer sees no button) and `scripts\agents-defaults.ps1 [-Apply]`; failed tools now show their error type. Tests: 2 backend, 9 browser checks | PASS |

| 14 | **CEO's PC after restoring the defaults** (2026-12-29 05:08): Omar researched HBR Clinics (hbrclinics.com) — WordPress/WooCommerce, bookings by WhatsApp and phone, score **70** with real page sources; Laila's strategy for the same lead built on it | **PASS** |
| 15 | Fixes from those screenshots: Arabic page addresses shown readable (not %d8%a7…); numbered steps packed in one sentence ("1. … 2. … 3.") split into separate items in every report — years and prices never split | PASS (363 backend, 13/13 browser) |

Found and fixed while testing:
- The latest-research lookup sorted by a column that doesn't exist (`created_at`). The test caught it before it could break Laila's lead tool.
- Page timings showed in the wrong order in Arabic.

## Known issues

- **A real run on the CEO's PC is still to do.** It needs internet access to reach real websites. Some sites block automated readers or need JavaScript to show content; then Omar says the site could not be read and works from the record.
- Omar doesn't discover new businesses; that's Phase 11b by design.
- The website reader connects directly, not through a proxy. That is normal for a home or office PC.
- Next: 9.4 WordPress Developer, the most sensitive (client websites). It will start with read-only checks and drafts, and any change will need approval.
