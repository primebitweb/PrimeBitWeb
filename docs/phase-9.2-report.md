# Phase 9.2 report — AI employee 3 of 5: the Sales Manager (Laila)

Date: 2026-12-28 · Branch: `phase-9/sales-manager` (built on `phase-9/project-manager`, PR #21)

## Objective

Laila runs the sales pipeline. She:
- reviews it;
- plans how to win one lead;
- drafts follow-up messages, proposals and quotations;
- answers questions.

She never sends anything, and she must not invent prices or addresses.

## Implemented

**Tasks** (`SM_TASK_TEXT`):
- `pipeline_review`: all open leads;
- `lead_strategy`: one lead, which is required;
- `question`: all leads or one.

Wrong combinations are refused before the model is asked: `lead_required`, `lead_not_supported` and `invalid_lead`.

**Tools** (read-only, `company.read`):
- `leads.pipeline`: every open lead with stage, service, source, country, value, owner, days in the pipeline, days since last contact, and follow-up (overdue days). Also won and lost in 30 days with the loss reasons, and how many leads had no contact for 14 days.
- `lead.detail`: one lead with notes, website, value, follow-up and the last 20 history entries (calls, WhatsApp, emails, meetings, notes).
- **Neither tool sends the email, phone or contact person.** The model only learns whether an email or phone exists.

**Token savings.** A one-lead task reads only `lead.detail`. The pipeline list is read only for a pipeline review or a general question.

**Report** (`SalesReport`, accepts loose model output):
- summary and answer;
- next step per lead, with a date and a risk;
- follow-ups due;
- sales performance;
- "how to win it";
- drafts (follow-up / proposal / quotation);
- risks and missing data.

**Checks.**
- Lead names in the report must exist in the data.
- **Amounts in drafts that are not in the data are flagged.** The platform has no price list, so prices must come from the lead's estimated value or be left as [PRICE]. Years are ignored, and Arabic digits are understood.

**Nothing is sent.**
- Default permissions are `company.read` and `drafts.create`. Drafts show with a **Copy** button.
- If the CEO later grants a sending permission, a suggestion becomes an approval request whose **target is the lead's own email or phone, set by the platform**. An address written by the model is ignored, and with no chosen lead the suggestion stays a draft.

**Database.** Migration `0015`:
- `agent_tasks` gets the kinds pipeline_review and lead_strategy, and `lead_id` (SET NULL);
- Laila gets her read tools, only if nobody had changed her yet.

**Workflow.** New built-in **Weekly sales review** (Sunday 11:00, off): one AI request; a notice to the owner, and a second one listing the follow-ups that are due.

**Screens.**
- Lead picker.
- New report sections: follow-ups, next steps, performance, strategy.
- Drafts with Copy, and warnings for invented leads and amounts.
- History rows show the lead's name.
- Arabic and English.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 341 tests (6 new for the Sales Manager; Phase 7 "no runtime" tests now use the WordPress Developer) | PASS 341/341 |
| 2 | Pipeline review: reads `leads.pipeline` + `leads.overview` only; **no email, phone or contact person** in what the model received; overdue days, last contact, value, won/lost and loss reasons correct; invented lead flagged | PASS |
| 3 | Without a chosen lead, a suggested email has no target → stays a draft even with `email.send` | PASS |
| 4 | Lead strategy: reads only `lead.detail`; other leads not sent; the history reaches the model; drafts normalised; **45,000 (the lead's value) accepted, 12,500 (invented) flagged**; drafts only by default (`not_permitted`) | PASS |
| 5 | With `email.send` granted: one **pending** approval request whose target is the lead's email, **not** the address the model wrote; nothing executed | PASS |
| 6 | Rules: strategy without lead, lead on a pipeline review, unknown lead, a Project Manager kind → refused, nothing sent to the model; question about one lead; viewer 403; deleting a lead keeps the task | PASS |
| 7 | Weekly sales review workflow: one AI request; the second notice lists "lead: next step" | PASS |
| 8 | ESLint, `tsc`, `next build` | PASS |
| 9 | Browser, 17 checks: Laila's own buttons and lead picker (no project picker); strategy needs a lead; review shows next steps, follow-ups, performance, risk and the invented lead ⚠; strategy shows 2 drafts, flags only the invented 2,500 (not 30,000), reads one tool; **Copy puts the draft on the clipboard**; drafts-only note; history shows the lead; workflow listed; English; 390 px; no page errors | PASS 17/17 |
| 11 | **CEO** (2026-12-28 19:29): "كله تمام" — approved | **PASS** |
| 10 | Upgrade from 9.1 with data (0014 → 0015): Laila's tools set, the workflow added (off), data kept; `test.ps1` "All checks passed" | PASS |

Found and fixed while testing:
- The amount check counted a year (2027) as a price.
- Stage and risk labels used the wrong translation keys.

## Known issues

- There is no price list for PrimeBitWeb's packages in the platform. Quotations use the lead's estimated value or [PRICE]. A packages catalog could come with the business modules (Phase 10).
- Leads have no readable code, so they are referred to and checked by name.
- Next: 9.3 Sales Researcher. It needs public web research, so it starts by choosing a safe way to search, and stays apart from the Lead Generation Center (Phase 11b).
