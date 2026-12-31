# Frontend

Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4. Source: `apps/web`.

## Identity

Same rules as primebitweb.github.io (identity book v2.0):

- Colours: navy `#010F2A`, blue `#1D56F8` (logo `#1C56F6`), mint `#36D5AA`, paper `#F1F3F1`, cards `#FFFFFF` / `#071233`.
- Radius 0 and no shadows anywhere (enforced in `app/globals.css`).
- The mint rule (`.rule`, 56×2 px, draws in 240 ms) is the only graphic device; it sits under every page title and marks the active menu item.
- Small labels: `.label` (11 px, uppercase, 0.15em tracking; Arabic 13 px, no caps).
- Fonts, self-hosted from npm: Barlow 400/600/700 (Latin), IBM Plex Sans Arabic 400/600 (Arabic). Arabic headings use line-height 1.34 and no letter-spacing.
- Logos: `public/logo-on-dark.svg`, `public/logo-on-light.svg`; browser icon `app/icon.svg` (official files).

## Structure

| Path | Content |
|---|---|
| `app/layout.tsx` | fonts, theme/language init script, providers |
| `app/login/page.tsx` | sign-in (bilingual, returns to `?next=` page; only same-site paths) |
| `app/(app)/layout.tsx` | navigation shell (sidebar, header, user menu) |
| `app/(app)/page.tsx` | Dashboard |
| `app/(app)/departments` | Departments list (search, inactive filter, create) |
| `app/(app)/departments/[key]` | Department detail (edit, activate/deactivate, delete, AI employees, history). Server page: the route param is read inside `<Suspense>` (Cache Components) |
| `app/(app)/agents` | AI employees list (search, department and status filters, create) |
| `app/(app)/agents/[key]` | AI employee profile: details, status control (`active` disabled until Phase 6), tools (empty state), responsibilities, instructions (role part editable, shared rules read-only), permissions checklist with approval badges, history |
| `app/(app)/clients` | Clients list: server-side search, status/source/account-manager filters, sort, 25 per page (previous page stays visible while the next loads) |
| `app/(app)/clients/[id]` | Client page: contact (mail/phone/website links), status buttons, details, notes, history; edit and delete dialogs |
| `app/(app)/leads` | Leads: pipeline board (a column per open stage with count and value, won/lost totals) or list (search, stage, follow-up, source filters, sort, paging); new-lead dialog |
| `app/(app)/leads/[id]` | Lead page: stage buttons, "Won — make client" (offers linking when the client already exists), mark lost (reason required) / reopen, next follow-up (quick picks), contact, details, activity log (add/remove), history |
| `app/(app)/projects` | Projects list (active by default; search by name, client or PRJ number; status, deadline, type, internal filters; sort; paging); new-project dialog |
| `app/(app)/projects/[id]` | Project page: status buttons (completing with open milestones asks first), details, milestones (tick instantly, add with due date, move up/down, remove) with progress bar, description, history |
| `app/(app)/tasks` | Tasks: "My tasks" / "All tasks", list or board (a column per status), search by title or TSK number, status / date / priority / project filters, sort, paging; change status straight from a row or card |
| `app/(app)/tasks/[id]` | Task page: status buttons (done with open subtasks asks first), details, description, subtasks (tick instantly, add, remove), link back to the parent, history |
| `app/(app)/approvals` | Approval queue (waiting first, soonest to expire), emergency-stop control, filters (status, action, asked by me), search, "Request approval" |
| `app/(app)/ai` | AI: connection (provider, address, model, key set or not — never the key), "Test connection" with the real answer, model and time, available models with "test this model", setup steps when nothing is configured, today's usage against the limits, AI pause (reason required), execution log with details |
| `app/(app)/notifications` | Your notifications: all / unread, by type (approvals, tasks, leads, system) with unread counts, mark one read/unread, mark all read (per type), paging; opening one marks it read and goes to what it is about |
| `app/(app)/approvals/[id]` | Request page: exact content, amount, fingerprint; approve (blocked during an emergency stop), reject with reason, withdraw; who asked (person or AI employee), related record, history |
| `app/(app)/activity`, `profile`, `settings`, `status` | Activity log, Profile, Settings, System status |
| `components/shell/app-shell.tsx` | `AppShell`, `Guard` (per-page sign-in check), language and theme toggles |
| `components/ui.tsx` | Card, PageHeader, Badge, Button, Skeleton, ErrorBox, Dialog, ConfirmDialog, error-text helpers |
| `components/departments/` | department form (create/edit) and detail |
| `components/agents/` | AI employee forms (profile, instructions) and detail |
| `components/clients/` | client form (create/edit) and detail |
| `components/approvals/` | request form, risk badge, time left, request page, emergency-stop control and the red banner shown to everyone while it is on |
| `components/tasks/` | task form (project search, "assign to me"), status select, task line info, task detail |
| `components/projects/` | project form (client search that works with any number of clients, budget numbers only), progress bar, due date, project detail |
| `components/leads/` | lead form, follow-up chip, date helpers and lead detail |
| `lib/i18n.ts` | all strings in Arabic and English (TypeScript checks both have every key), date/number formatting |
| `lib/prefs.tsx` | language + theme (localStorage, applied before paint) |
| `lib/session.tsx` | signed-in user; language synced with the account |
| `lib/api.ts` | API client (cookie session, timeout, error codes) |

## Language and direction

- Arabic (RTL) is the default; English (LTR) via the header button or Settings.
- The choice is applied before the first paint (no flash) and, when signed in, saved to the account (`preferred_language`). At sign-in the account's language wins.
- Layout uses logical CSS (start/end), so RTL needs no separate styles. Numbers use Latin digits in both languages.
- API error codes are translated (`err_<code>` keys); unknown errors fall back to the server message.

Mixed-direction text (emails, phone numbers, dates inside Arabic lines) is isolated with `<bdi>` so its order is not scrambled.

Phone fields (`components/phone-input.tsx`, `lib/phone.ts`): a country list (names in the UI language, Arab countries first) and a number box checked live against that country's rules; pasting `+966…` switches the country; Save stays disabled while the number is invalid. Numbers are shown as `+20 100 123 4567` with a WhatsApp link.

Next.js keeps the previous page mounted but hidden after client navigation (instant "back"); end-to-end checks count only visible elements.

Dialogs focus their first field only when they open; a re-render of the page behind them never moves the cursor.

## Theme

Light, Dark or System (follows Windows). Stored in the browser; applied before paint.

## Pages and data

All numbers come from the API (`GET /api/v1/dashboard/summary`, `/audit-logs`, `/auth/me`, `/system/overview`). Blocks are shown only when the user's role allows them (e.g. security and activity need `audit.read`). Modules that do not exist yet are listed under "Coming in later phases" with their phase number, never as numbers.

Each page has loading (skeleton), error (message + retry) and empty states. Signed-out visitors are sent to `/login?next=<page>`.

## Next.js 16 note

With Cache Components, a layout must always render `{children}`. The sign-in check therefore lives in each page (`<Guard>`), not in the layout. `Guard` uses no URL hooks (it reads `window.location` only when redirecting), so pages with dynamic segments can be prerendered.

## Ended sessions

`apiFetch` sends a `pbw:session-ended` event on any 401 except sign-in. `SessionProvider` then switches to signed-out, and `Guard` opens `/login?next=<page>&ended=1`. The sign-in page explains that the session ended and returns to `next` afterwards.

## Notification bell

`components/notifications/bell.tsx` sits in the header for everyone with `notifications.read`. It shows the unread count (99+ above 99) and the latest 8, with "mark all read" and "view all". It refreshes every minute while the tab is visible, on focus, and after changes (`pbw:notifications-changed`). When the count changes it sends `pbw:notifications-arrived` so an open notifications page refreshes too. Texts come from `n_<type>` keys with values from `params`; each value is wrapped in `<bdi>` so Arabic and English names mix correctly (`notification-view.tsx`). Old notifications fall back to the stored English title.

## AI employees at work (Phase 7)

The AI employee page (`components/agents/agent-detail.tsx` + `agent-work.tsx`):
- **Give a task** (with `agents.run`, active employee with a runtime): "Today's brief", "Weekly report", or a question.
- **The report** (`TaskReport`): summary, answer, priorities, deadlines, decisions for the CEO, risks, missing data. Task codes are shown as small badges; codes not found in the data are red with ⚠.
- **"How it was checked"**: verified references, the data it read (tool by tool, failed or not permitted), approval requests it prepared (links), suggestions not sent for approval and why, and "nothing was sent or changed".
- **Earlier tasks**, opened in a dialog, plus 30-day metrics.
- **Memory**: on/off, notes (`agents.manage` adds and forgets), recent report summaries.
- **Tools**: tick to assign; each shows the permission it needs.
- **Model**: company model or its own.
- When the employee can't work, the page says why (no provider / not active / not built yet).

`components/agents/brief-card.tsx` is the Executive Assistant's latest brief on the dashboard (with `agents.run`), with "Today's brief" to run a new one in place.

## Workflows (Phase 8)

- `/workflows`: the engine (running, last check, or why it is off; the emergency stop), each workflow with its schedule, next run, last or current run, **Run now** and **Turn on / off** (with `workflows.manage`), and the latest runs.
- `/workflows/[key]`: what each step does (AI task with or without company data, notice to whom, approval, share), how many AI requests a run makes, the schedule editor (by hand / every day / every week, time in company time), the owner, and its runs.
- `/workflows/runs/[id]`: the run as a timeline. Each step shows its status, output (report summary or answer, the notice in the reader's language, the message to approve or share), attempts and errors, and links to the AI report (dialog) and the approval request. While the run is active the page re-reads it (every 3 s while working, 10 s while waiting; a database read, no AI use). **Cancel** while it waits, **Try again** after a failure.
- Approvals show "Workflow" as the requester with a link to the run, and the low-risk label; the request form never offers workflow-only actions.
- Notifications: the "Workflows" category; workflow notices are written by the workflow in both languages and shown in the reader's language; team announcements show the whole message.

## Project Manager (Phase 9.1)

- The work panel shows each employee's own task buttons (from the runtime's `kinds`). For the Project Manager there is a **project picker**: "All active projects" or one project (a plan needs one; the hint says one project means fewer AI tokens).
- The report adds project health (on track / at risk / off track), blockers and "who should take the unassigned tasks". People not in the team are red with ⚠ and listed under "How it was checked".
- **Plan (draft)**: milestones with their tasks, dates, owners and "done when". With `projects.manage` and `tasks.manage`, tick milestones and press "Add … to the project"; afterwards the report shows who added it, when, and the new task codes.
- History rows show the project code.

## Sales Manager (Phase 9.2)

- A **lead picker** ("All open leads" or one lead; a strategy needs one). The hint says contact details are never sent to the AI.
- The report adds: follow-ups due, next step per lead (with risk), sales performance, "how to win it", and **drafts** (follow-up message, proposal, quotation) with a **Copy** button and the note "drafts only: nothing is sent". Unknown leads and amounts not in the data are red with ⚠.
- History rows show the lead's name.

## Sales Researcher (Phase 9.3)

- Same lead picker; "Research this lead" needs one lead.
- The report adds: the **qualification score** (computed by the system), the five criteria with level, evidence and source, what was found (each with its source), opportunities, questions for the first call, and **the website that was read** (pages with status and time, platform, HTTPS, mobile, WhatsApp, social, pages skipped by robots.txt).
- A source is a link only if it is a page that was read; any other source is red text with ⚠.

## WordPress Developer (Phase 9.4)

- Same project picker. **Review the website** needs a project (its client's website is read). **Implementation plan** sits next to the text box: type the requirement, choose the project, press it.
- The report adds: the website as a visitor's browser sees it (WordPress / WooCommerce versions, themes, plugins with versions, HTTPS, PHP version leaks, security headers ✓/✗, home page speed and images), findings sorted by severity with area, evidence, fix and hours, what is already good, the plan with hours, **the total hours added up by the system**, **code drafts** (left-to-right, Copy, where it goes, how to test, a red warning on risky code) and the test plan.
- A Project Manager's plan keeps its "Add to project" card; a developer's plan never shows it.
- Every report section has `min-width: 0` so a long code line scrolls inside its box instead of widening the page on a phone.

## Services & packages (Phase 10.1)

- `/services` (sidebar "Services & packages", `services.read`): cards with the name (Arabic or English), code, type, prices in every currency ("starting from" before the price, "per month / year / hour" after it), delivery days, and a "Hidden" badge.
- Search, type filter, and Shown / Hidden / All (shown by default).
- With `services.manage`: **Add a service** and **Edit** open a dialog (names, type, pricing, prices — numbers only, one per currency, add/remove a currency — includes one per line, delivery days, shown, descriptions in both languages); **Hide/Show**; **Delete** with a confirmation that suggests hiding instead.
- Dashboard "Coming in later phases" now lists 10.2 quotations, 10.3 invoices and payments, 10.4 financial reports.

## Quotations (Phase 10.2)

- `/quotations` (sidebar "Quotations", `quotations.read`): table with title and code, customer (lead or client), total and "then … per month", status (with "Expired" when a sent quotation is past its validity), valid-until; search and status filter (open, each status, expired).
- `/quotations/new` (`?lead=` / `?client=` preselects the customer): title, lead or client, currency (follows the lead's), quotation language, dates (empty = today and 14 days), lines from the catalog (name, description = what the package includes, billing and the price in the quotation's currency are filled; changing the currency re-prices catalog lines) or typed, discount (percent or amount), tax, notes. A live preview of the totals; the server computes the real ones.
- `/quotations/[id]`: the document as the client sees it, in the quotation's own language (not the screen's), with **Print / PDF** (prints the document only, A4 — "Save as PDF" in the print window), **Edit** (drafts only, terms editable), **Mark as sent** (confirmation: the system doesn't send anything; locks the quotation), **Client accepted / rejected**, **Make a copy**, **Cancel**, **Delete draft**.
- Lead and client pages: a "Quotations" card with their quotations and a "New quotation" shortcut.
- Sales Manager drafts of type quotation/proposal: **Make a quotation** opens a draft priced from the catalog, with warnings (a code not in the catalog, no price in the currency).

## Invoices and payments (Phase 10.3)

- `/invoices` (sidebar "Invoices", `invoices.read`): "still owed" and "overdue" per currency; table with title and code, customer, total, left to pay, status (draft / unpaid / partly paid / paid / cancelled, plus "Overdue"), due date; search and filters.
- On an accepted quotation: **Invoice this quotation** — full amount (while nothing is invoiced), stages 50% / 30% / 20% (only those that still fit) or any %, with how much is already invoiced.
- `/invoices/new` (`?lead=` / `?client=`): the same editor as quotations, with a due date (empty = 7 days).
- `/invoices/[id]`: total / paid / left; **Issue** (confirmation: locks it, nothing is sent), **Record a payment** (amount defaults to what is left, date, method, reference, note), payments list with **Remove** (confirmation), **Make a copy** (e.g. next month's care plan), **Cancel** (no payments), **Delete draft**, **Print / PDF**. The printed invoice shows paid and balance, a "Paid" or "Cancelled" stamp, and "How to pay" from `COMPANY_PAYMENT_INFO`.
- Lead and client pages: an "Invoices" card.

## Financial reports (Phase 10.4)

- `/reports` (sidebar "Financial reports", `finance.reports`): period presets (this month, last 3 months, this year, last 12 months, dates — an end before the start is explained on the page), a currency switch when there is more than one currency, four tiles (collected, invoiced, still owed today, overdue today), collected per month as thin bars with a hover tooltip (collected and invoiced) and a "Show as a table" view, who owes the most (overdue first), quotations written in the period with win rate and accepted value, services sold (accepted quotations), how clients paid.
- **Print / PDF** prints the report only, on white even in dark mode.
- Dashboard "coming" (updated 2026-12-31): 12 (AI workforce: tasks, team leaders, handoffs), 13 (Lead Generation Center, continued) and 14 (final QA).

## Finance automations (Phase 11.1)

- Workflows page: two new built-ins, switched off — **Daily money watch** and **Monthly plan invoices**. The schedule editor has **Every month** with the day (1–28) and time.
- Their steps are labelled "Money check" and "Monthly invoices" and say they run without AI. A run shows the money report (overdue, due soon, quotations expiring / expired yesterday) or the drafts made, with a link to the invoices.

## Email (Phase 11.2)

- Settings → **Email notifications** (everyone): tick which notifications also come by email (approvals, tasks, leads, workflows, system) and the address (empty = sign-in email).
- Settings → **Email account (sending)** (`settings.manage`): sender, server, "password set in .env ✓" (never shown), counts, **Send test email** with a clear answer for each problem (wrong App password, blocked port, TLS…), and the latest emails with their status and error.

## Sidebar groups (CEO request, with Phase 11.2)

- The sidebar is grouped into sections that open and close: **Sales** (leads, clients), **Money** (services, quotations, invoices, financial reports), **Projects & tasks**, **AI & automation** (AI employees, workflows, approvals, AI), **Company & system** (departments, activity log, system status). The dashboard stays on top.
- The group of the page you are on opens by itself; your clicks open or close the others. A group you can't see any page of is hidden.
- The list scrolls inside the sidebar, and **Profile** and **Settings** stay pinned at the bottom, so they are reachable on any screen height (also in the phone menu).

## Quotations and invoices by email (Phase 11.3)

- **Send by email** on a quotation (draft or sent, with lines) and on an issued invoice. The dialog has: To (the customer's email), CC, subject and message in the document's language (editable), "send me a copy" (hidden), where replies go, a preview of the email as the client gets it, and a sentence saying nothing is sent until **Send now**.
- After sending: a notice with who got it, the quotation becomes "sent", and a "Sent by email" list on the document (status, CC, time, error). A warning in the dialog when email isn't set up.


## Outside access and the website form (Phase 11.4)

- API calls go to `/api` on the same address (forwarded by the web app), so the phone uses one address through Tailscale. The status card shows "Same address (/api…)" when `NEXT_PUBLIC_API_URL` is empty.
- **Settings → Access from outside and the website form** (`settings.manage`): the system address and whether it opens from outside, whether the form is on, its public address, allowed websites, limits, messages in the last 30 days, and the ready HTML + script to paste into the website (with **Copy the code**). The snippet posts as a plain form (no preflight), clears the form on success and shows a message in Arabic or English.
- A new notification type `lead.received` ("New message from the website: {name}", with the service and the start of the message).

## Notifications with sound (Phase 11b)

- `app/manifest.ts` + icons (`public/icons`, `app/apple-icon.png`): the system can be added to the Home Screen as an app. `public/sw.js` shows push notifications and opens their page; it caches nothing.
- `lib/push.ts` (turn on/off for this device, which needs a tap; iPhone outside the Home Screen app gets the steps instead), `lib/sound.ts` (a short Web Audio chime after the first tap). **Settings → Notifications with sound**: turn on/off here, categories, test, devices, in-app sound.
- The bell checks every 30 s and chimes on new notifications unless this device already gets push; a push refreshes an open bell right away.

## Lead Generation Center foundation (Phase 11b.1)

- Board: eight open stages; closed row has won, lost and not relevant. Cards and list show priority and score; list filters by priority and sorts by score. **Do-not-contact list** page at `/leads/do-not-contact`.
- Lead form: industry, priority, where found, next step; a duplicate answer shows the existing lead(s) with links.
- Lead page: priority/score badges, red do-not-contact and amber duplicate banners (with merge), "Not relevant", **Score and priority** (reasons with points and basis; the total adds up as you type), **What we know** (findings by area with basis badge and source), and delete with "add to the do-not-contact list".

## Website analysis (Phase 11b.2)

- Lead page → **Website analysis** card: run / run again (up to a minute; "try later" within 10 minutes), the last result at a glance (HTTPS, platform, speed, phones, SEO, footer year, public contact) and the suggested score. **Score and priority** gets *Fill from the website analysis*. **What we know** marks automatic findings and has *Save Omar's opinions from his latest research*.

## AI employees on tasks (Phase 12.1)

- Task page → **AI employee** card (`components/tasks/ai-work.tsx`): choose / give / take back, ask for an output (with an optional note), live status while it is made (polls every 4 s), the output (Markdown rendered safely by `components/markdown.tsx` — text only, no HTML), code drafts with Copy, questions / assumptions / next steps, checks, tokens; review buttons; versions.
- Tasks list shows the AI employee and the output status on each task; **Hand out overdue tasks** dialog (`components/tasks/handout.tsx`).

## Projects follow their tasks (Phase 12.2)

- Task form: milestone select for the chosen project; tasks show "◆ milestone".
- Project page: progress caption ("2 of 3 tasks done"), milestones with "x/y tasks · ticks itself" (checkbox locked), "ready to close" bar with **Close the project**, warning for a completed project with open tasks, **Hand out to AI employees** for the project's open tasks, "(automatic, because of TSK-…)" in the history. Changing a task's status on the project page refreshes progress and milestones.

## Team leaders (Phase 12.3)

- Department page: **Team leader & follow-up** card (`components/departments/team-card.tsx`): leader select, team, the two switches (the box ticks at once and goes back if saving fails), lists of overdue / waiting for review / failed / unassigned / working tasks with links, **Follow up now** and its result. Viewers see the lists only.
- Workflows: the `team_leads` step is described on the workflow page, and its report is shown in the run.

## Handoffs between departments (Phase 12.4)

- Task page, AI employee card: `components/tasks/stages.tsx` — template picker with its department chain, "first department starts" (token note), the stages as cards (number, title, department, AI employee, status; the current one highlighted), **Skip this stage**, **Remove the stages**.
- Review: when another stage follows, **Approve and hand to <department>** with "starts on it right away"; on the last stage, "approve and mark the task done" is ticked. Each version shows its stage.
- Task lists: "stage n/m · department" badge.

## Finding new leads (Phase 13.1)

`components/leads/campaigns.tsx`, used by `/leads/campaigns` and `/leads/campaigns/[id]`:
- **List:** today's count and the data source.
- **New campaign form:** goal cards, city, industry or partner chips, filters and limits.
- **Detail page:**
  - scan / preview / add buttons; the job's progress is polled every 3 s;
  - scan tables, one for industries and one for partners;
  - the preview list with why places were left out and the limits;
  - the last import, and the leads found;
  - pause and delete.

The sidebar has "Find leads" under Sales, and the most specific nav item is the one highlighted.

## Messages by AI employees (Phase 13.2)

`components/messages/messages.tsx`:
- **MessageCard:** status, editable subject and text, the writer's notes, approve and send, reject with a reason; it polls while the message is being written.
- **RecordMessages:** on the lead, client, invoice (issued and unpaid) and project pages: write buttons by employee, and that record's messages.
- **MessagesPage** (`/messages`, with filters) and **MessagePage** (`/messages/[id]`, linked from approvals).
- **MessagingCard:** on an employee's page: off / with approval / auto, with the daily limit and an explicit confirmation.

The campaign page has "write first messages" for its leads, and the sidebar has a "Messages" link under AI & Automation.

## Lead reports (Phase 13.3)

`/leads/reports` (`components/leads/lead-report.tsx`):
- period buttons;
- tiles for new leads, contacted, replied and won;
- horizontal bars in one colour, each with its number, for the funnel, the messages by employee and the pipeline;
- tables of campaigns, industries and cities;
- the "Today" list;
- print / PDF.

It is linked from the leads page and the sidebar, and the workflow page describes the `leads_report` step.
