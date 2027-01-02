# PrimeBitWeb AI Company OS

A company operating system for PrimeBitWeb: one dashboard for the CEO, with AI employees that work under human supervision. Built phase by phase; each phase is tested and approved before the next one starts.

**Current state (2027-01-02): Phases 0–11, the first part of the Lead Generation Center (11b.1, 11b.2), 12.1 (AI employees take on tasks), 12.2 (projects follow their tasks), 12.3 (a team leader per department), 12.4 (handoffs between departments), 12.5 (new AI employees for Marketing, Support and Finance), 13.1 (finding new leads in public data), 13.2 (messages by AI employees, with approval or automatic within limits), 13.3 (lead generation reports) and 14 (final checks: security review, backups, operations guide) are done, 15.1 (WhatsApp messages, sent by the CEO from his phone) 15.2 (reading replies from the inbox) and 15.3 (automatic follow-ups).** The full plan and status are in [docs/development-roadmap.md](docs/development-roadmap.md).

## What works today

- **Company:** departments, clients, CRM and leads, projects (progress and milestones follow their tasks), tasks and subtasks, approvals, notifications.
- **AI employees on tasks:** give a task (or all overdue ones, or a project's) to an AI employee; they deliver the work as a draft; the CEO approves, sends back with a note, or rejects.
- **AI employees** (each works through tools; anything external waits for CEO approval; global emergency stop):
  - Nour, Executive Assistant: daily briefs and weekly reports.
  - Karim, Project Manager: project reviews and plans.
  - Laila, Sales Manager: pipeline reviews and lead strategy.
  - Omar, Sales Researcher: researches leads from their public website, with sources.
  - Youssef, WordPress Developer: site audits and implementation plans.
  - Mariam, Marketing Specialist; Hassan, Customer Support Specialist; Mona, Finance & Admin Assistant (reads invoices, quotations and payments): they answer questions and deliver work on tasks (added in 12.5 as drafts; activate them to use them).
- **Team leaders and handoffs:** each department's leader hands out and follows up its tasks; tasks can move between departments in stages (Sales → Operations → Engineering → Delivery).
- **Workflows** (LangGraph): scheduled and manual runs, a finance watch, and monthly invoices.
- **Money:** a services and packages catalog (EGP / SAR / USD), quotations, invoices and payments, and financial reports.
- **Email:** notifications by email, and quotations and invoices sent to clients by email after confirmation.
- **Outside access without a domain:** open the system privately from your phone through Tailscale; your website's contact form turns messages into leads.
- **Notifications with sound** on the phone (Home Screen app) and on the computer (Chrome or Edge), plus a chime inside the app.
- **Finding new leads:** campaigns by city, industry and goal (no website, website to improve, partner companies) in Overture Maps' open business data; scan, preview, then add.
- **Messages by AI employees:** Laila writes to leads, Hassan replies to clients, Mona sends payment reminders, Karim delivery messages. Each one is sent after the CEO's approval, or automatically within a daily limit for an employee he allows; there's an opt-out link and do-not-contact is always respected. They can also write a WhatsApp message, which you open in WhatsApp and send yourself. Replies are read from the inbox (read-only): the lead moves to responded, «إلغاء» goes to do-not-contact, bounced emails are flagged. Laila can follow up by herself with leads who didn't answer.
- **Lead reports:** found → contacted → replied → won, messages, campaigns, industries and cities, and a weekly summary.
- **Lead Generation Center, first part:**
  - lead stages and priority;
  - a score built from stated reasons;
  - findings marked as verified, AI assessment, estimate or missing;
  - duplicates refused, with a merge;
  - a do-not-contact list;
  - website analysis that measures facts and suggests a score (no AI).

## Stack

| Part | Technology |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4 (`apps/web`) |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2, psycopg 3 (`apps/api`) |
| Database | PostgreSQL 16, Alembic migrations |
| AI | Provider abstraction (any OpenAI-compatible endpoint, e.g. FreeLLMAPI), LangGraph workflows |

## Quick start (Windows PowerShell)

Needs Python 3.11+, Node.js 20.9+, Git and PostgreSQL 16. The full guide, including email, the phone and notifications, is [docs/setup.md](docs/setup.md).

```powershell
git clone https://github.com/primebitweb/PrimeBitWeb.git "PrimeBitWeb AI Company OS"
cd "PrimeBitWeb AI Company OS"
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1         # once, and after updates that add packages: packages + .env
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1       # after every update: create/migrate/seed the database
powershell -ExecutionPolicy Bypass -File .\scripts\create-admin.ps1  # once: the CEO account
powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1           # every day (builds the web app when the code changed)
```

- App: http://localhost:3000 (Arabic by default; sign in at /login)
- API docs: http://localhost:8000/api/docs · Health: http://localhost:8000/api/v1/health
- For development with live reload, use `scripts\dev.ps1` instead of `run.ps1`.

After `git pull`, run `setup.ps1` if the update added packages (the PR or report says so), then `db-init.ps1`, then `run.ps1`.

Run the automated checks: `powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1`

Day-to-day running, updating, **backups and restore**, and troubleshooting: [docs/operations.md](docs/operations.md).

## Scripts

| Script | What it does |
|---|---|
| `setup.ps1`, `check-env.ps1` | Install packages, create `.env`, check the tools |
| `db-init.ps1` | Create or upgrade the database, add missing seed rows |
| `create-admin.ps1`, `set-password.ps1` | The CEO account, reset a password |
| `run.ps1` / `dev.ps1` | Start the system: daily use (built, on this PC only) or development (live reload) |
| `online.ps1` | Tailscale: open the system from your phone, open the website form to the internet (`-Action status/stop/key`) |
| `push-keys.ps1` | Make the key pair for notifications with sound |
| `leads-pilot.ps1` | Try the lead source: count a city's businesses per industry in Overture Maps (changes nothing) |
| `email-test.ps1` | Send a test email with the SMTP settings |
| `inbox-test.ps1` | Check that the inbox can be read (IMAP, changes nothing) |
| `ai-test.ps1` | Test the AI provider settings |
| `agents-defaults.ps1` | Reset AI employees' tools and permissions to their defaults |
| `services-import.ps1` | Import the services and packages catalog |
| `backup.ps1` / `restore.ps1` | Back up the database (also once a day by `run.ps1`) / put a backup back |
| `test.ps1` | All automated checks |

## Repository layout

```
apps/
  api/        FastAPI backend: app/core (settings, security, email, push…), app/api/v1 (routes), app/ai (runtime, tools,
              website reader), app/workflows, app/models, app/db; tests/
  web/        Next.js frontend: app/ (pages), components/, hooks/, lib/, public/ (icons, service worker)
database/     Alembic migrations, seeds (JSON), schema.sql (generated)
ai/           AI employee definitions, prompts and workflow definitions
docs/         setup, operations (backups), architecture, security, database, frontend, roadmap, vision, phase reports
scripts/      Windows PowerShell scripts (see above)
backups/      database backups (made by the scripts; not in git)
.env.example  backend settings template (copy to .env; secrets stay only in .env)
```
