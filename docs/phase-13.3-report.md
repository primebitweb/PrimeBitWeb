# Phase 13.3 report — Lead generation reports

## Objective

Show the CEO how lead generation is going: what came in, who was contacted, who replied, what was won, and which industries and cities work best. All of it comes from counts, with no AI and no tokens.

## Implemented

**`app/core/lead_report.py`**
- **Funnel for the period.** Leads added in the period are followed to where they are now: new → contacted → replied → won, plus lost, with the rates. "Contacted" means a message was sent, or the lead's stage is contacted or later.
- **Sources** of those leads.
- **By industry and by city:** found / contacted / replied / won and the reply rate. Rows with fewer than 5 leads are not ranked.
- **Messages sent in the period:**
  - totals by kind and by employee;
  - how many were automatic;
  - how many of the leads written to replied since;
  - how many are waiting for approval;
  - how many were rejected, not sent or expired.
- **Campaigns** as they are today, and totals by goal.
- **Today:**
  - overdue follow-ups and follow-ups due today;
  - high-priority new leads nobody contacted yet;
  - leads not contacted yet, and how many of them have an email;
  - the pipeline by stage.

**API:** `GET /reports/leads?from&to` (`leads.read`). The default period is the last 30 days; the longest is 3 years.

**Workflow:**
- New step `leads_report`.
- Seeded workflow **Weekly lead generation report** (`leads-weekly`): Sunday 09:20, off until turned on. It notifies the CEO with the week in a few lines.

**Web:**
- **Leads → Lead reports** (also in the sidebar).
- Period buttons, tiles, single-colour bars with their numbers, and tables of campaigns, industries and cities.
- The "Today" list, print / PDF, and a note on how the counting works.

**Docs:** setup 3ab, architecture, frontend, security, roadmap (13.3 done; 14 next; WhatsApp and inbox reading added to "Later"), README.

No migration, no new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 457 passed (new `test_lead_report.py`: 2) |
| Browser 13.3 (14 checks) | 14/14 |
| Upgrade check: copy at 0032 → `db-init.ps1` (weekly workflow added) + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

The unit tests check, with known data:
- the funnel and its rates;
- that a lead from 90 days ago is outside a 30-day period;
- sources, industries, messages (sent, automatic, waiting, rejected) and the reply rate of the leads written to;
- the campaign row, follow-ups, high-priority leads and the pipeline;
- the weekly lines and the workflow step;
- the API's period checks.

The browser checks cover:
- the tiles: 9 / 5 / 3 / 1;
- "3 of 5 replied" and the messages by employee;
- the campaign row (60%) and the industries table;
- "Today";
- other periods;
- the workflow page and a run that notifies the CEO;
- the phone layout;
- no page errors.

## Known issues

- Replies are known only from the lead's stage: someone has to move a lead to "Replied", because the inbox isn't read yet. Until then, the reply rate depends on keeping stages up to date.
- Counts follow each lead's current stage. A lead that replied and was later lost counts as lost, not as replied.
- No export to Excel yet; print / PDF only.

## Next phase

14: final quality assurance. That means:
- a full pass over every module on the CEO's PC and phone;
- security checks;
- backups and restore;
- performance with real data;
- documentation cleanup.
