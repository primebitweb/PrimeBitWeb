# Vision — AI Lead Generation & Growth Center

> Schedule (2026-12-31): the foundation and website analysis were built as Phase 11b.1–11b.2; finding leads, outreach and reports are Phase 13.1–13.3, after Phase 12 (AI workforce). See [the roadmap](../development-roadmap.md).

Status: **planned, not started.** This file records the CEO's requirements (received 2026-12-25) and how they fit the system. Nothing here is built yet. It goes on the roadmap after Phase 11 because it needs the AI runtime, background jobs and communication integrations from earlier phases.

> The CEO's instruction stands: do not start this module, do not interrupt or replace the current roadmap, and add tables, services or dependencies only when an approved phase needs them.

## Goal

Find potential clients for PrimeBitWeb's WordPress / WooCommerce services. Start with Egypt and Saudi Arabia, then the GCC and international markets. Research and qualify them, manage them in the CRM, and prepare sales work with little manual effort. Every external action still needs a human decision.

## Requirements

**A. Lead Researcher.** Finds businesses, brands, online stores and companies through permitted public sources. Searches by country, city, industry, business type and audience. Finds public websites and contact details. Saves the source of every lead, plus when and how it was found. Avoids duplicates.

**B. Website analysis.** Looks at public websites for opportunities in:
- design and UX,
- WordPress / WooCommerce,
- speed,
- mobile,
- technical issues,
- e-commerce,
- conversion,
- maintenance.

It must separate verified findings from AI hypotheses. It never invents problems, scores, business details or technical findings.

**C. Qualification and scoring.**
- A transparent score that explains its reasons.
- It weighs relevance, likely demand, website condition, estimated opportunity, market, legitimate public contact channels, and value when there is enough evidence.
- Requested statuses: New, Researching, Qualified, High Priority, Contact Prepared, Contacted, Responded, Negotiation, Won, Lost, Not Relevant.

**D. CRM.** Each lead has:
- name, website, country and city, industry, public contacts,
- source, research date,
- website analysis, opportunities, score, recommended services,
- status, notes and history,
- assigned AI employee, next recommended action.

The CRM needs search, filters, sorting and categories.

**E. AI Sales Manager.** Reviews and prioritises qualified leads and recommends services and next actions. Prepares personal messages and proposals. Tracks follow-ups and the pipeline, and reports on sales. Everything is based on recorded research and evidence.

**F. Outreach.** Email, WhatsApp Business (official APIs through approved providers) and other permitted channels. Covers drafts, follow-up sequences, history, replies where the provider supports them, and campaigns. **A human approves every external message.** The AI never sends, contacts, publishes or commits on its own.

**G. Campaigns.**
- Settings: name, country, city, industry, category, website type, services, qualification criteria, research frequency, maximum research limits, status.
- Scheduled research and monitoring, within provider limits and the law.

**H. Reports.**
- Lead counts: discovered, qualified, high priority.
- Breakdowns by country, industry and campaign.
- Score distribution and pipeline.
- Outreach activity, conversion when there is enough data, and AI employee performance.
- Every number comes from recorded data.

**AI employees.** The work covers Lead Researcher, Website Analyst, Qualification Specialist, Sales Research Assistant and AI Sales Manager. Do not create a separate agent where a shared service or workflow is better. Each AI employee has:
- responsibilities and instructions,
- authorised tools and permission limits,
- run history, error handling and performance tracking,
- human supervision where needed.

**Security, compliance, data quality.**
- Respect site terms and access limits; use only permitted public sources and legitimate integrations.
- Follow privacy and data-protection law.
- Do not bypass sign-ins, paywalls, CAPTCHAs or technical limits.
- Collect no unnecessary personal data; no spam or unauthorised bulk messages.
- Record the source and collection date of every data point.
- Data can be corrected or deleted.
- No duplicates; audit logs for everything.
- Human approval for every external action.
- Always label each fact as **verified**, **AI assessment**, **estimate** or **missing**.

## What already exists and will be reused

| Need | Already built | Phase |
|---|---|---|
| Leads, stages, owner, follow-ups, history, conversion to client (duplicate client name/email refused at conversion) | `leads`, `lead_activities`, Leads screens | 5.4 |
| Human approval before email, contacting clients, proposals; one use, exact content; emergency stop | `approval_requests`, `consume_approval()`, `system_controls` | 5.7 |
| Follow-up reminders | notifications | 5.8 |
| Audit of every change | `audit_logs` | 2–3 |
| AI employees with permission limits (`research.public`, `drafts.create`, `email.send`, `client.contact`) | `agents`, `app/ai/policy.py` | 5.2 |
| **Omar — Sales Researcher** and **Laila — Sales Manager** | seeded AI employees in Sales & Business Development | 2 |

Omar covers the Lead Researcher, Website Analyst and qualification work, using shared tools rather than three new agents. Laila is the AI Sales Manager.

## What it depends on

| Dependency | Phase |
|---|---|
| AI provider and a real model test | 6 |
| AI runtime: tools, run history, the approval guard in use | 7 |
| Workflow engine + background jobs and schedules (campaigns, scheduled research) | 8 |
| Omar and Laila working | 9 |
| Email and WhatsApp Business providers, website fetch/analysis tools | 11 |

## Architecture decisions (for when it is built)

1. **Stages vs. priority.** Today's lead stages (5.4) are: new, contacted, qualified, proposal, won, lost. When the module is built, a migration adds the missing ones: researching, contact prepared, responded, negotiation, not relevant. Existing leads keep their stage. "High Priority" becomes a separate **priority/score** field, not a stage, so a lead can be "qualified" and high priority at once.
2. **Findings with provenance.** Website and business findings are stored as separate rows. Each row has a type (`verified` / `ai_assessment` / `estimate` / `missing`), its source URL and collection time, and the AI employee that produced it. A score keeps its reasons. Nothing is written into lead fields without a source.
3. **Duplicates.** Leads have no duplicate check today. The module adds normalised keys (website domain, E.164 phone, email) with a check before saving, and merges instead of creating a second lead.
4. **Do-not-contact list.** Kept per email, phone and domain. Outreach checks it before preparing a message. Deleting a lead on request also adds it there, so it is not rediscovered.
5. **WhatsApp.** Only through the official Business API with approved templates, and only to people who opted in or contacted us first. Never bulk.
6. **Background jobs in PostgreSQL** (Phase 8), not a new service. The CEO's PC has 8 GB RAM and no Docker. Campaign limits are enforced per run and per day.
7. **Outreach goes through approvals.** Every message is an approval request with its exact text. Sending calls `consume_approval()` and stops during the emergency stop.
8. **Public sources only,** respecting `robots.txt` and terms. Which search/data providers to use is decided when the phase starts. No provider names or keys are assumed now.

No conflict with the current implementation was found. The planned changes to existing work are decisions 1 and 3 (new lead stages and duplicate keys, through migrations), and they will be proposed for approval when the phase starts.
