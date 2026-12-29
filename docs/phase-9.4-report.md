# Phase 9.4 report — AI employee 5 of 5: the WordPress Developer (Youssef)

Date: 2026-12-29 · Branch: `phase-9/wordpress-developer` (built on `phase-9/sales-researcher`, PR #23)

## Objective

Youssef reviews the public website of a project's client the way a WordPress / WooCommerce engineer would, and writes implementation plans and code drafts for a requirement the CEO types.

He **never changes a website**. The platform holds no client credentials, and anything that would change a site needs the `website.modify` permission (not in his defaults) plus the CEO's approval. Even then, a person carries out the change.

## Implemented

**Site review** (`app/ai/siteaudit.py`, built on the safe reader from 9.3; standard library only). It reads only what a visitor's browser receives: up to 3 pages of the same site (robots.txt respected), their headers, and the files they reference. From that it reports:
- WordPress and WooCommerce versions (generator tags);
- themes, and whether a child theme is used;
- plugins with versions (from `?ver=`);
- HTTPS, and whether http:// sends visitors to https://;
- security headers (HSTS, CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy);
- `Server` and `X-Powered-By` (PHP version leaks);
- home page time and size, scripts that block rendering, CSS files, images without alt or lazy loading, http:// files on https pages;
- H1 count, description, canonical, Open Graph.

It **never** requests login pages, xmlrpc, readme, REST user lists or other hidden paths. The test checks the exact paths requested.

**Tools.**
- `site.audit` needs `research.public`, and reads the website saved on the project's client.
- `project.detail` now also carries the client's website and the **latest site audit in short**.

**Tasks.**
- `site_audit`: project required. Reads `project.detail` and `site.audit`.
- `implementation_plan`: project and written requirement required. Reads `project.detail` only, building on the latest audit without reading the site again.
- `question`: without a project, it reads `projects.overview`.

**Report** (`DevReport`, accepts loose model output):
- findings: area, severity, evidence, source, fix, hours;
- strengths;
- plan steps with hours;
- code drafts (language, where, code kept verbatim, how to test);
- test plan, questions, risks.

**Checks.**
- **Total hours are added up by the platform.** A range "2-4" counts as 4, and text that isn't a number is ignored.
- Sources must be pages that were read, or headers.
- **Risky code is flagged**: eval, base64_decode, shell functions, remote include, DROP/TRUNCATE, DELETE without WHERE, file writes, security-disabling settings.
- If `website.modify` is granted, the approval target is the client's site from the record, never the model's address.

**Database.** Migration `0017`:
- the kinds `site_audit` and `implementation_plan`;
- Youssef's tools and permissions (read, drafts, public research; **no** `website.modify`), only if nobody had changed him yet.

**Screens.**
- A "Review the website" button.
- An "Implementation plan" button next to the text box.
- The website panel.
- Findings sorted by severity, the plan with hours, and the system's total.
- Code drafts: left-to-right, Copy, where it goes, how to test, a red warning on risky code.
- The Project Manager's "Add to project" card appears only on his plans.
- A long code line scrolls inside its box instead of widening the page on a phone.

**Also in this phase** (from the CEO's tests of 9.3):
- the **Default settings** card on every employee's page, plus `scripts\agents-defaults.ps1`;
- failed tools show their error type;
- Arabic page addresses are shown readable;
- numbered steps sent in one sentence are split.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 369 tests (6 new for Youssef) | PASS 369/369 |
| 2 | Site review: WordPress 6.4.2, WooCommerce 8.2.1, astra + astra-child, elementor 3.18.0, contact-form-7 5.8; PHP/7.4.33 leak; HSTS and CSP missing, X-Frame-Options present; 2 render-blocking scripts, 2 images without alt, 1 not lazy, 2 H1; robots-blocked page skipped; **only `/robots.txt`, `/`, `/about` requested** | PASS |
| 3 | Site audit task: reads `project.detail` + `site.audit`; no client email or phone sent; severities normalised; "2-4" → 4 h; **total 8.5 h added by the platform**; invented source flagged; **eval flagged**; code kept with its line breaks; change suggestion dropped (`not_permitted`) | PASS |
| 4 | With `website.modify` granted: one **pending** approval whose target is the client's website, **not** the model's address; nothing executed | PASS |
| 5 | Implementation plan: refused without text (nothing sent); requirement stored and sent as "REQUIREMENT FROM THE CEO"; reads only `project.detail`; **no site request**; includes the latest audit | PASS |
| 6 | Rules: site audit without a project, another employee's kind → refused; question without a project reads `projects.overview` | PASS |
| 7 | ESLint, `tsc`, `next build` | PASS |
| 8 | Browser, 15 checks: buttons need a project (and text); website panel (versions, child theme, PHP leak), plugins with versions, headers ✓/✗; findings high → low; total 6.5 h; risky code warning; code left-to-right with its lines; **Copy**; plan from a typed requirement with no site reading (total 14 h); no "Add to project" on a developer's plan; English; **390 px with no sideways scroll** (fixed: a long code line had widened the page); no page errors | PASS 15/15 |
| 9 | Karim 20/20, Omar 13/13, Laila 17/17 browser tests rerun after the shared changes | PASS |
| 10 | Upgrade from 9.3 with data (0016 → 0017): Youssef's tools and permissions set; `agents-defaults.ps1` reports all five match; `test.ps1` "All checks passed" | PASS |

| 11 | **CEO's PC** (2026-12-29 05:44): real site audit (AGT-0018: slow server response 3342 ms, missing H1, images without alt, missing security settings) and an implementation plan built on it (AGT-0019, 28.5 h) with qwen/qwen3.8-27b; approved ("موافق") | **PASS** |

## Known issues

- The model may assume details it cannot see (e.g. the hosting company); the report lists them under questions, and the plan is a draft for review.
- Versions are only what the site shows publicly. Many sites hide them, so Youssef says "unknown" instead of guessing.
- No live speed measurement (Core Web Vitals), only signals from the HTML. A PageSpeed API could be added later with a key.
- With this, **all five AI employees work.** Next is Phase 10 (remaining business modules).
