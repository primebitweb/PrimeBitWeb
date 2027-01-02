# Setup on Windows

Lightweight by design: no Docker, no local AI models, two terminal windows.

## 1. Install the tools (once)

Check what you have: `powershell -ExecutionPolicy Bypass -File .\scripts\check-env.ps1`

Install anything missing with winget, then **open a new PowerShell window**:

```powershell
winget install Git.Git
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
# PostgreSQL is needed from Phase 2 (installs as a Windows service that starts with Windows).
winget install PostgreSQL.PostgreSQL.16
```

The winget install runs unattended and, per EDB's guide, sets the `postgres` user's password to `postgres`. Use that in `DATABASE_URL` for local development (or change it in pgAdmin and update `.env`).

## 2. Get the code and install packages

```powershell
git clone https://github.com/primebitweb/PrimeBitWeb.git "PrimeBitWeb AI Company OS"
cd "PrimeBitWeb AI Company OS"
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

`setup.ps1` creates `apps\api\.venv`, installs the Python and npm packages, and creates `.env` and `apps\web\.env.local` from the examples (existing files are never overwritten).

## 3. Settings

Root `.env` (backend):

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test` or `production` |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | browser origins allowed to call the API (the origin of `APP_URL` is added by itself) |
| `DATABASE_URL` | `postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/primebitweb` | replace `CHANGE_ME` with your PostgreSQL password |
| `DB_CONNECT_TIMEOUT` | `3` | seconds |
| `COMPANY_TIMEZONE` | `Africa/Cairo` | decides what "today" means for lead follow-ups (IANA name). Optional: missing means Cairo |

`apps\web\.env.local` (frontend, optional): leave `NEXT_PUBLIC_API_URL` empty. The web app forwards `/api` to the backend (`API_INTERNAL_URL`, default `http://127.0.0.1:8000`), so one address works on this PC and from the phone. An old value of `http://localhost:8000` still works on this PC and is ignored on other devices. Restart the web app after changing it.

## 3b. Database (from Phase 2)

1. Install PostgreSQL (step 1) and check the service is running: `Get-Service postgresql*` → `Running`.
2. In `.env`, set the password in `DATABASE_URL` (`postgres` if installed with winget, unless you changed it).
3. Create, migrate and seed:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1
```

Expected output ends with `Rows: departments=7, agents=5, ... Done.` Running it again is safe. Details: [database.md](database.md).

## 3c. CEO account (from Phase 3)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\create-admin.ps1
```

It asks for your email and name, then the password twice at a hidden prompt (at least 12 characters). Then open http://localhost:3000/login.

- Forgot the password, or the account is locked: `powershell -ExecutionPolicy Bypass -File .\scripts\set-password.ps1`
- A read-only user: `powershell -ExecutionPolicy Bypass -File .\scripts\create-admin.ps1 -Role viewer`
- List users: `cd apps\api; .\.venv\Scripts\python.exe -m app.cli list-users`

Security details: [security.md](security.md).

## 3d. AI provider (from Phase 6)

The app talks to an AI provider through its backend; the key stays in `.env` and is never sent to the browser. Default and recommended on Windows: **FreeLLMAPI** (free models from several providers behind one key; light on memory).

1. Install the FreeLLMAPI desktop app from the **Microsoft Store** (search "FreeLLMAPI"), or the `.exe` installer from https://github.com/tashfeenahmed/freellmapi/releases/latest.
2. Open its dashboard from the tray icon and add at least one free provider key on the **Keys** page (for example Groq or Google AI Studio — each provider's site gives a free key). FreeLLMAPI checks each key.
3. Copy the **unified key** (starts with `freellmapi-`) from the tray icon.
4. In `.env`:
   ```
   AI_PROVIDER=freellmapi
   AI_API_KEY=freellmapi-...
   AI_MODEL=auto
   ```
   The desktop app listens on `http://127.0.0.1:31415/v1` (the default). If you run FreeLLMAPI from source or Docker instead, add `AI_BASE_URL=http://localhost:3001/v1`.
5. Check it from PowerShell in the project folder (sends one real request and prints the answer):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\ai-test.ps1
   ```
   Add `-Model <name>` to try one model from FreeLLMAPI's list.
   or restart `dev.ps1` and press **Test connection** on http://localhost:3000/ai.

Any other server with the OpenAI-compatible API works with `AI_PROVIDER=openai_compatible`, `AI_BASE_URL=...` and `AI_MODEL=...` (a model that server lists). Daily limits: `AI_DAILY_REQUEST_LIMIT`, `AI_DAILY_TOKEN_LIMIT` (0 = no limit).

## 3e. The Executive Assistant (from Phase 7)

1. The AI provider must work first (section 3d, `scripts\ai-test.ps1` prints "AI provider: OK").
2. Open http://localhost:3000/agents/executive-assistant ("نور"), and under **Status** choose **Active**.
3. Press **Today's brief**, **Weekly report**, or write a question. It takes from a few seconds to a minute (the free model's speed).
4. The report shows what it read and how it was checked. Codes it mentions that are not in the company data are marked ⚠. Nothing is sent outside the system; external suggestions become approval requests only if you gave it that permission.
5. **Memory**: write notes it should always follow (for example "keep reports short"). The dashboard shows the latest brief.

## 3f. Workflows (from Phase 8)

1. Phase 8 adds Python packages (LangGraph). After pulling, run `scripts\setup.ps1` once, then `scripts\db-init.ps1` (it creates the workflow tables and LangGraph's tables).
2. The workflow engine runs inside the API (`WORKFLOW_WORKER=true` in `.env`, the default; it checks every `WORKFLOW_POLL_SECONDS`, default 15). Nothing else to start.
3. Open http://localhost:3000/workflows. Both built-in workflows are **off**. Press **Run now** to try one, or **Turn on** to let it run on its schedule (the daily brief at 08:30, the weekly review on Sunday at 09:00 — change it on the workflow's page). Turning on doesn't run times that already passed.
4. The weekly review waits for your approval before sharing the team message: open the request from the run page or **Approvals**.
5. Each run uses the AI only for its AI steps (the page shows how many). The PC must be on and `dev.ps1` running at the scheduled time.

## 3g. The Project Manager (from Phase 9.1)

1. Open http://localhost:3000/agents/project-manager ("كريم") and set **Status** to **Active**.
2. **Project review**: leave "All active projects" or choose one project. **Project plan**: choose a project first.
3. A plan is a draft: tick the milestones you want and press **Add … to the project**. Owners that are not people in your team are left unassigned.
4. Optional: turn on the **Weekly projects review** workflow on http://localhost:3000/workflows (Sunday 10:00).

## 3h. The Sales Manager (from Phase 9.2)

1. Open http://localhost:3000/agents/sales-manager ("ليلى") and set **Status** to **Active**.
2. **Pipeline review** for all open leads, or choose a lead and press **Lead strategy** for a plan and drafts.
3. Drafts are never sent: press **Copy**, edit, and send it yourself. Amounts marked ⚠ were not in your data — check them (there is no price list in the system yet).
4. Optional: turn on the **Weekly sales review** workflow (Sunday 11:00).

## 3i. The Sales Researcher (from Phase 9.3)

1. Open http://localhost:3000/agents/sales-researcher ("عمر") and set **Status** to **Active**.
2. Make sure the lead has its **website** filled in (on the lead's page). Choose the lead and press **Research this lead**.
3. Omar reads up to 4 pages of that website (`RESEARCH_MAX_PAGES` in `.env`), respecting the site's robots.txt. Your PC needs internet access. Sites inside your own network are never read.
4. Laila's next strategy for that lead uses Omar's research automatically.

## 3i-b. The WordPress Developer (from Phase 9.4)

1. Open http://localhost:3000/agents/wordpress-developer ("يوسف") and set **Status** to **Active**.
2. The project's client must have its **website** filled in (on the client's page).
3. Choose the project and press **Review the website**. For a plan, type the requirement in the text box (e.g. "online booking with WhatsApp confirmation"), choose the project and press **Implementation plan**.
4. Code is a draft: copy it and try it on a staging copy. Nothing is ever changed on the client's site from here.

## 3k. Services & packages (from Phase 10.1)

1. Add the starting catalog (the packages from primebitweb.github.io with suggested EGP / SAR / USD prices; rules in `docs/pricing-guide.md`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\services-import.ps1
   ```
   It adds only services whose name is missing, so running it again never overwrites your edits. Then review the prices at http://localhost:3000/services (or **Add a service** for anything else you sell).
2. Laila (Sales Manager) quotes only from these prices; if her "Default settings" card shows **Services & prices** missing, press **Restore the defaults**.

## 3l. Quotations (from Phase 10.2)

1. Optional: in `.env`, set what is printed at the top of quotations — `COMPANY_NAME`, `COMPANY_WEBSITE`, `COMPANY_EMAIL`, `COMPANY_PHONE`, `COMPANY_ADDRESS` (empty values are hidden) — and restart `dev.ps1`.
2. http://localhost:3000/quotations → **New quotation**, or **New quotation** on a lead's page, or **Make a quotation** under a Sales Manager draft.
3. **Print / PDF** → "Save as PDF", send it yourself, then **Mark as sent**.

## 3m. Invoices and payments (from Phase 10.3)

1. Optional: in `.env`, `COMPANY_PAYMENT_INFO=` what clients need to pay you (bank account, InstaPay address…), printed on invoices under "How to pay"; restart `dev.ps1`.
2. On an accepted quotation → **Invoice this quotation** (full amount or a 50 / 30 / 20 % stage), or http://localhost:3000/invoices → **New invoice**.
3. **Issue invoice** → **Print / PDF** → send it yourself. When money arrives: **Record a payment**.

## 3n. Financial reports (from Phase 10.4)

http://localhost:3000/reports — pick a period; each currency is shown on its own. **Print / PDF** for a copy.

## 3o. Finance automations (from Phase 11.1)

On http://localhost:3000/workflows, turn on **Daily money watch** (a notice each morning only when invoices are overdue or due, or quotations expire) and **Monthly plan invoices** (drafts on the 1st for last month's monthly plans — review and issue them). Both run without AI, so they use no tokens. Change the time or day on their page.

## 3p. Email (from Phase 11.2)

The system sends email from one account of yours. With Gmail:

1. https://myaccount.google.com → **Security** → **2-Step Verification**: turn it on if it's off.
2. At the bottom of the 2-Step Verification page → **App passwords** (or https://myaccount.google.com/apppasswords) → name it `PrimeBitWeb OS` → **Create** → copy the 16 letters (shown once).
3. In `.env` (the password without spaces):
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_SECURITY=starttls
   SMTP_USERNAME=you@gmail.com
   SMTP_PASSWORD=abcdefghijklmnop
   SMTP_FROM_NAME=PrimeBitWeb
   APP_URL=http://localhost:3000
   ```
   Another provider: its host and port (465 → `SMTP_SECURITY=ssl`).
4. Test: `powershell -ExecutionPolicy Bypass -File .\scripts\email-test.ps1 -To you@gmail.com` — "Sent", or the exact problem.
5. Restart `dev.ps1`, then Settings → **Email notifications**: tick what you want by email. Settings → **Email account** shows the latest emails.

If Gmail says the password is wrong: use the App password, not your normal one; changing your Google password cancels App passwords (make a new one).

**If the email lands in Spam.** The first emails from a new automatic sender often do.
1. Open it in Spam and press **Not spam**.
2. Add the sender address to your contacts.
3. In Gmail search, use the filter options → `from:` the sender address → **Create filter** → tick **Never send it to Spam**.

The system already sends what providers expect: a Date, a Message-ID, the sender's name, text + HTML, `Auto-Submitted`, and no links to `localhost`. Before emailing **clients** (11.3), send from an address on your own domain with SPF, DKIM and DMARC records, so their inboxes trust it.

## 3q. Quotations and invoices by email (from Phase 11.3)

1. Set `COMPANY_EMAIL` in `.env` to where client replies should go (and restart).
2. Make sure the lead or client has an email.
3. Open the quotation (or an issued invoice) → **Send by email** → check the address, message and preview → **Send now**.

For clients' inboxes to trust your emails, send from an address on your own domain with SPF, DKIM and DMARC records (see 3p).

## 3r. Open the system from your phone, and receive your website's contact form (from Phase 11.4)

No domain or server is needed: the system keeps running on this PC and Tailscale (free for personal use) gives it an HTTPS address.

**A. Run the system for daily use**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1
```

It builds the web app when the code changed (the first time takes a minute or two), then starts the API and the web app on this PC only (`127.0.0.1`). `dev.ps1` still works for development.

**B. Tailscale on the PC and the phone (once)**

1. PC: install Tailscale from https://tailscale.com/download/windows and sign in (Google account is fine).
2. Phone: install the Tailscale app (App Store / Google Play) and sign in **with the same account**.
3. In the Tailscale admin page (https://login.tailscale.com/admin/dns): make sure **MagicDNS** is on and turn on **HTTPS Certificates**.

**C. Turn on outside access**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\online.ps1
```

- It opens the whole system **privately** at `https://<pc-name>.<tailnet>.ts.net`: only devices signed in to your Tailscale account can open it.
- It prints the line to put in `.env`, e.g. `APP_URL=https://my-pc.tail1234.ts.net`. Put it, then close the system windows and run `run.ps1` again. Sign-in cookies become Secure and email links open on the phone.
- On the phone, with Tailscale connected, open that address and sign in.
- If Tailscale prints a link (to allow HTTPS or Funnel for your account), open it, allow, and run the script again.
- `-Action status` shows what is open; `-Action stop` closes outside access (the system keeps working on this PC). Both stay on after a restart of the PC; the system itself must be running.

**D. The website contact form (optional)**

1. Make a key: `powershell -ExecutionPolicy Bypass -File .\scripts\online.ps1 -Action key`, and put the printed `INTAKE_KEY=...` in `.env`.
2. `INTAKE_ORIGINS=https://primebitweb.github.io` (your website; already the default in `.env.example`).
3. Restart the system (`run.ps1`) and run `online.ps1` again: it also opens **only the form** to the internet at `https://<pc-name>.<tailnet>.ts.net:8443/intake/website` (Tailscale Funnel). Nothing else of the system is public: the API refuses every other Funnel request (403 `public_access_blocked`).
4. Check it from the phone with Wi-Fi off (mobile data, Tailscale off): `https://<pc-name>.<tailnet>.ts.net:8443/intake/ping` should show `{"ok":true,"enabled":true}`.
5. **Settings → Access from outside and the website form → Copy the code**, and paste it into your website where the form should appear (on GitHub Pages: into the page's HTML, then commit).
6. Every message becomes a new lead (source "Website", stage "New") and a notification (also by email if you turned on "Leads" emails). A second message from the same email or phone within 30 days is added to the same open lead.

Messages arrive only while the PC and the system are on; when they are off, the visitor sees "not sent, try again later". For 24/7, move the system to a server later and change `APP_URL` (and `INTAKE_PUBLIC_URL` if the form address changes).

| Variable | Default | Meaning |
|---|---|---|
| `INTAKE_KEY` | empty (off) | 16+ random characters; placed in the website's HTML, so it identifies your site but is not a password |
| `INTAKE_ORIGINS` | empty | websites whose visitors may send the form |
| `INTAKE_PER_ADDRESS_PER_HOUR` | `5` | messages per hour from one internet address |
| `INTAKE_PER_HOUR` | `30` | messages per hour from everyone together |
| `INTAKE_PUBLIC_URL` | empty | the form's public base address; empty = `https://<APP_URL host>:8443/intake` |

## 3s. Notifications with sound on the phone and the computer (from Phase 11b)

1. Make the server's key pair once: `powershell -ExecutionPolicy Bypass -File .\scripts\push-keys.ps1`. Put the two printed lines (`VAPID_PUBLIC_KEY=…`, `VAPID_PRIVATE_KEY=…`) in `.env` and restart the system (`run.ps1`). Keep the private key secret; making new keys later turns notifications off on every device until each one turns them on again.
2. **Computer:** open the system in Chrome or Edge → **Settings → Notifications with sound → Turn on notifications** → Allow. Then **Send a test notification**. Windows shows it with a sound while the browser is running (even if the system's tab is closed).
3. **iPhone** (iOS 16.4 or later): open the system in Safari (Tailscale on, ad blocker off) → Share → **Add to Home Screen**. Open it from the new PrimeBitWeb icon, sign in, then **Settings → Turn on notifications** → Allow → **Send a test notification**. Notifications arrive through Apple even when Tailscale is off; opening one needs Tailscale. Sound and banners follow iPhone **Settings → Notifications → PrimeBitWeb** and Focus.
4. Choose which notifications come with sound (approvals, tasks, leads, workflows, system). Each device can be turned off on its own; a device whose push service says it is gone is removed by itself.
5. The system also plays a short chime inside the open app when a new notification arrives (on devices that don't get push), which can be turned off in the same card.

## 3t. Lead Generation Center — foundation (from Phase 11b.1)

- Stages now: New → Researching → Qualified → Contact prepared → Contacted → Responded → Proposal → Negotiation → Won / Lost / Not relevant. Existing leads keep their stage.
- Priority (high / normal / low), industry, where and when the lead was found, the AI employee in charge, and the recommended next step are on the lead form.
- **No duplicates:** a lead with the same website (domain), email or phone as another is refused with a link to the existing one. Older duplicates show a banner on the lead page with **Merge into this one** (activities and findings move, empty details are filled, the other is deleted).
- **What we know:** each finding has an area (design, WordPress / WooCommerce, speed, mobile, technical, e-commerce, conversion, maintenance, business, contact) and a basis: *verified* (needs the address where it can be checked), *AI assessment*, *estimate* or *missing*.
- **Score:** the sum of its reasons (each with points and its basis), between 0 and 100; the list sorts by score.
- **Website analysis** (from 11b.2, on the lead page): reads the lead's public website and saves what it measures (HTTPS, WordPress / WooCommerce and versions, speed, phones, SEO basics, footer year, public contact, analytics) as *verified* findings with the page, plus a suggested score ([rules](lead-scoring.md)). No AI and no tokens. **Save Omar's opinions** copies Omar's latest research (opportunities and summary) into the findings as *AI assessment*, without calling the AI again.
- **Do-not-contact list** (Leads → Do-not-contact list): emails, phones and websites never to contact or add again. Deleting a lead can add its email, phone and website there (when the person asked to be removed). A lead that matches shows a red banner.

## 3u. AI employees working on tasks (from Phase 12.1)

- **On a task page → AI employee:** choose an employee (the system suggests one from the task's words: design/development/testing → Youssef; client approval, plans, follow-up → Karim; quotations and sales → Laila; research → Omar; anything else → Nour) → **Give the task** → optionally write a note for this version → **Ask … to do it**.
- The output is made in the background (you can leave the page). When it is ready you get a notification (with sound if you turned it on). The output shows the work itself (plan, text, message draft, checklist or code drafts), questions to answer, assumptions, next steps, and the tokens used.
- **Approve** (optionally also marking the task done), **Ask for changes** (write what should change: the same employee makes a new version with your note), or **Reject**. Every version is kept.
- **Tasks → Hand out overdue tasks:** lists overdue open tasks without an AI employee with the suggested employee (no AI). Untick what you don't want, then **Give them** or **Give them and start** (each started task uses the AI, one after another).
- A task that names another task (e.g. "Implement the header (TSK-0004)") gets that task's approved output as input: that is how work is handed over until department handoffs (12.4).
- Outputs are drafts: nothing is sent to clients, published or changed on a website. Nothing starts during the emergency stop or while the AI is paused; waiting outputs start when it is lifted.

## 3v. Projects follow their tasks (from Phase 12.2)

- In a task's form, choose the project's **milestone** the task belongs to (tasks added from Karim's plan are linked already).
- A milestone with tasks shows "2/3 tasks" and ticks itself when they are all done (and unticks if one reopens). Milestones without tasks are ticked by hand as before.
- Project **progress** is the share of its tasks that are done (or of milestones when it has no tasks).
- A project in **Planning** moves to **In progress** when work starts on one of its tasks.
- When every task and milestone is done, you get a notification and a green bar on the project with **Close the project** — the project is never closed by itself. A project marked completed with open tasks shows a warning.
- Project page → Tasks → **Hand out to AI employees**: the project's open tasks (overdue or not) without an AI employee.
- Automatic changes appear in the project's history as "(automatic, because of TSK-…)".

## 3w. Team leaders (from Phase 12.3)

- Each department's **team leader** is one of its AI employees: Nour (Executive), Laila (Sales), Karim (Operations), Youssef (Engineering). The database update sets these only where no lead was chosen. Change it on the department page.
- Department page → **Team leader & follow-up**:
  - what is overdue, waiting for your review, failed, being worked on, or has nobody on it (with links to the tasks);
  - **Follow up now**: the leader gives the department's unassigned tasks that are overdue or due within 2 days to the right employee in the team (the leader takes the rest);
  - "Hands out tasks" (on by default) and "Starts work by itself" (off by default; uses the AI/tokens, up to 3 overdue tasks per department per run; you still review every output).
- The same follow-up runs every morning (08:40) in the **Team leaders' daily follow-up** workflow once you turn it on (Workflows page). You get one short notification only when something needs attention. No AI and no tokens unless a department starts work by itself.
- Which department a task belongs to: the AI employee working on it, or, for a task without one, the same word rules as the hand-out (e.g. "quotation" → Sales, "implement/page" → Engineering).

## 3x. Handoffs between departments (from Phase 12.4)

- On a task's page → AI employee card → **Move it between departments…**: choose stages:
  - **New website project**: Sales (scope and quotation draft) → Operations (plan) → Engineering (build) → Engineering (test) → Operations (delivery);
  - **Change or fix on a client website**: build → test → delivery;
  - **Proposal for a new client**: research → proposal → kickoff plan.
- Each stage's department team leader gives the task to the right AI employee. Tick "The first department starts right away" to have the first output made at once (uses the AI).
- When a stage's output is ready, **Approve and hand to …** finishes the stage and hands the task, with every approved output so far, to the next department. "… starts on it right away" (ticked by default) asks for the next output at once; untick it to start later (no tokens). **Send back** keeps the task in the same stage.
- **Skip this stage** moves on without an output; **Remove the stages** takes the task out of them (outputs stay).
- On the last stage, approving can also mark the task done (ticked by default). Task lists show "stage 2/5 · Operations".
- The templates live in `ai/stages/templates.json` (each stage: department, optional AI employee, title, what it delivers). A department with no active AI employee cannot be in a new task's stages.

## 3y. New AI employees (from Phase 12.5)

Three AI employees join the empty departments. A database update adds them as **drafts**, so they use no tokens until you activate them (employee page → Status → Active):

| Employee | Department | Reads | Works on |
|---|---|---|---|
| Mariam (مريم), Marketing Specialist | Marketing | services and prices, projects | social posts, content calendars, campaigns, website copy, articles, case studies |
| Hassan (حسن), Customer Support Specialist | Support | projects, tasks, client counts | understanding and sorting client requests, reply drafts, troubleshooting checklists, help articles |
| Mona (منى), Finance & Admin Assistant | Finance/HR/Admin | unpaid invoices, sent quotations, payments of the last 30 days (no contact details) | payment reminder drafts, what is owed, contract / onboarding / hiring / admin checklists |

- Each one is its department's team leader. A draft employee leads nobody until it is activated.
- Tasks with their words are suggested to them: invoices or contracts → Mona; posts, content or campaigns → Mariam; enquiries or complaints → Hassan.
- You can ask them questions on their page, and give them tasks.
- They draft only. Publishing, contacting a client, sending or paying would each need a permission they don't have, and always the CEO's approval.
- New stage template **Client support request**: Support (understand and sort) → Engineering (fix) → Engineering (test) → Support (reply to the client).

## 3z. Finding new leads (from Phase 13.1)

The source is **Overture Maps Foundation**'s open places data: businesses only, no personal data, license CDLA Permissive 2.0. It is free and needs no key.

- **Try it once (recommended):**
  `powershell -ExecutionPolicy Bypass -File .\scripts\leads-pilot.ps1 -City mansoura`
  This counts the city's businesses per industry, with and without their own website. It changes nothing in the system. The first read of a city takes a few minutes and needs the internet; the city is then kept in `data\overture` (a few MB).
- **Leads → Find leads → New campaign.** Choose:
  - a **goal**:
    - *businesses without a website* (offer a new one; a social page only counts as no website);
    - *businesses whose website needs work* (each new lead's website is read by the website analysis and scored);
    - *partner companies* (agencies, software, design / print / photo studios to work with);
  - a **city**: Mansoura, Cairo, Giza, Alexandria, Tanta, Zagazig, Riyadh, Jeddah, Dammam & Khobar or Mecca;
  - **industries** (none chosen = all);
  - **limits**.
- On the campaign's page:
  1. **Scan the city:** counts per industry and partner type.
  2. **Preview:** the businesses an import would add now. Already-found ones, duplicates of existing leads and do-not-contact ones are left out.
  3. **Add n leads:** they become new leads with source "Public data", a score from fixed rules (see `docs/lead-scoring.md`), the service and the next step for their goal.
- **Limits:**
  - per import, 50 by default (up to 200);
  - per campaign, 300 by default;
  - per day for all campaigns: `LEADS_DAILY_IMPORT_LIMIT` (200).
- One campaign works at a time, in the background. You get a notification when a scan or an import ends.
- **Pause** stops a campaign. Deleting one keeps the leads it found.
- Nothing contacts anyone. Messages to leads come in Phase 13.2, always after your approval (or, if you allow it for one employee, automatically within limits).
- `.env`: `OVERTURE_RELEASE` is empty = the latest release; `LEADS_DAILY_IMPORT_LIMIT`.

## 3aa. Messages by AI employees (from Phase 13.2)

Each AI employee writes only the messages its job covers:

| Employee | Messages | To |
|---|---|---|
| Laila (Sales) | first message, follow-up | a lead |
| Hassan (Support) | support reply (you write what the client asked) | a client or a lead |
| Mona (Finance) | payment reminder | an issued, unpaid invoice's customer |
| Karim (Operations) | delivery message | a project's client |

- **Turn it on per employee:** employee page → **Sending messages**:
  - *Doesn't send* (default);
  - *Sends after my approval*: each message waits for you, with a notification with sound; it goes out the moment you approve it, on the message or on the approvals page;
  - *Sends by itself, within a daily limit*: a standing approval you confirm explicitly. Past the limit, messages wait for you.
  - This exception to "every external message needs the CEO's approval" is yours to give, one employee at a time.
- **Write:** on a lead, client, invoice or project page → **Messages from AI employees** → the employee's button. On a campaign's page, **Laila: write first messages to n leads** queues up to 50.
- **Review:** the message page shows the subject and the text (you can edit both), and the writer's assumptions and questions. **Approve and send** sends exactly what you see; **Reject** asks why. The **Messages** page lists everything, waiting first.
- **Never sent:**
  - to the do-not-contact list;
  - without an email address;
  - during the emergency stop;
  - twice as a first message.
- **Opt-out:** first messages and follow-ups end with an opt-out line. When the website form is online (Tailscale Funnel), a link is added; opening it adds the address to do-not-contact and stops any message waiting for it. Replies come to `COMPANY_EMAIL` (Reply-To); from Phase 15.2 the system reads them (section 3ad).
- **After a first message:** the lead moves to *contacted*, gets an email activity, and a follow-up date 4 days later.

## 3ac. WhatsApp messages (from Phase 15.1)

The same employees can write a message for WhatsApp instead of email. **The system never sends anything on WhatsApp: you send it yourself.**

1. On a lead, client, invoice or project page → **Messages from AI employees** → choose **Send by: WhatsApp** → the employee's button. On a campaign's page: **Laila: write WhatsApp messages to n leads** (the ones with a phone; up to 50).
2. When it is written you get a notification with sound. On the message (or **Messages → WhatsApp to send**) you can change the text.
3. Press **Open in WhatsApp**: WhatsApp opens on that number with the message typed in (the app on the phone, WhatsApp Web on the computer). Press send there.
4. Back in the system, press **I sent it ✓**. The lead moves to *contacted*, gets a WhatsApp activity, and a follow-up date 4 days later. Or **Reject** if you won't send it.

- Works without turning on "Sending messages" for the employee (that setting is for email), because you are the one who sends.
- Only mobile numbers: landlines (e.g. `+20 50 …`) are refused or skipped, with the reason. Numbers without a country code are read as Egyptian.
- First messages and follow-ups end with a line: *reply «إلغاء» if you don't want more messages*. When someone replies that, add their number to the lead's **do-not-contact** list; waiting messages to that number can't be marked sent.
- Use the WhatsApp Business app on your phone, so the messages come from the company number.

## 3ad. Reading replies from the inbox (from Phase 15.2)

The system reads the replies to the AI employees' emails from the company inbox — the same Gmail account it sends from.

1. **Gmail, once:** Gmail → ⚙ **See all settings** → **Forwarding and POP/IMAP** → **Enable IMAP** → Save.
2. **Test:** `powershell -ExecutionPolicy Bypass -File .\scripts\inbox-test.ps1` signs in and counts the last 14 days' emails. It reads none of them and changes nothing.
3. **Turn it on:** put `INBOX_READ=true` in `.env` and restart `run.ps1`. It checks every 5 minutes (`INBOX_POLL_MINUTES`). The first check reads only the last 14 days.

What it does with each new email:

| Email | What happens |
|---|---|
| A reply to one of our emails, or from a lead / client we know | Kept. The lead moves to **responded**, gets the reply in its history and a follow-up **today**; follow-ups still waiting for it are cancelled; you get a notification with sound. |
| A short «إلغاء» / unsubscribe / stop | The address goes on **do-not-contact**; every message waiting for it is cancelled; you are told. |
| An automatic reply (out of office) | Kept, nothing changes. |
| Our email came back (address doesn't exist) | The message is marked **came back**; you are told. |
| Anything else (newsletters, other people) | Skipped: only its sender and reply headers are looked at; its text is never downloaded or kept. |

- **Where:** **Replies** in the sidebar (filters: replies, asked to stop, came back, auto-replies; **Check now**), on each message, on the lead's history, and in the notifications.
- **Read-only:** nothing in Gmail is marked as read, moved or deleted.
- The account is `SMTP_USERNAME` / `SMTP_PASSWORD`; set `IMAP_USERNAME` / `IMAP_PASSWORD` only for another mailbox.
- WhatsApp replies aren't read (they are on your phone).

## 3ae. Automatic follow-ups (from Phase 15.3)

**Where:** Laila's page → **Sending messages** → **Automatic follow-ups**. Tick it, choose after how many days without an answer (default 4) and how many follow-ups per lead (1–3, default 2), then save.

- **Who:** leads Laila wrote to (a first message or a follow-up was sent) that are still *contacted* and whose follow-up date has come. Leads you contacted by phone or by hand are left to you.
- **How:** on the same channel as the last message.
  - **Email:** it goes the usual way. It waits for your approval, or goes out by itself within the daily limit if you allowed Laila to send by herself.
  - **WhatsApp:** it waits for you to send it from WhatsApp.
  - If email sending is off for Laila, only WhatsApp follow-ups are written.
- **When:** the system looks every 5 minutes, Sunday to Thursday from 9:00 to 18:00 (change with `FOLLOW_UP_DAYS` and `FOLLOW_UP_HOURS` in `.env`), at most 10 at a time.
- **It stops:**
  - when the lead replies (with inbox reading on, section 3ad; or when you move the lead to *responded*);
  - when the lead is closed or on do-not-contact;
  - after the last follow-up: you get a notification *"didn't reply after n follow-ups: call or close?"*, and the lead shows it as its next step for today.
- On the Messages page these are marked **scheduled follow-up**.

## 3ab. Lead reports (from Phase 13.3)

**Where:** Leads → **Lead reports** (also in the sidebar). Choose the last 7, 30 or 90 days, the last 12 months, or your own dates.

**What's on the page:**
- **New leads → contacted → replied → won**, with the rates and where the leads came from.
- **Messages:** how many were sent, how many automatically, and by which employee and kind. It also shows how many of the leads written to replied, how many messages are waiting for your approval, and how many were rejected or not sent.
- **Today:**
  - overdue follow-ups and follow-ups due today;
  - high-priority leads nobody contacted yet;
  - leads not contacted yet, and how many of them have an email;
  - the pipeline by stage.
- **Campaigns:** each campaign's found / contacted / replied / won, as they are today.
- **By industry and by city:** what replies best. Rows with fewer than 5 leads are greyed out (too few to compare).

**How the counting works:** new leads in the period are followed to where they are now. "Contacted" means a message was sent, or the lead's stage is contacted or later.

**Weekly report workflow:** **Weekly lead generation report**. It runs every Sunday at 09:20, from when you turn it on, and sends you the week in a few lines. No AI, no tokens.

## 3j. AI employees' default settings

Each AI employee is built with default tools, permissions and memory (`ai/employees/employees.json`). A database update fills them only if nobody had changed that employee yet, so an employee you edited earlier (status, tools…) can miss them — its report then says the data was unavailable.

- **On the employee's page**: the **Default settings** card says whether it matches; if not it lists what is missing or extra, and **Restore the defaults** puts them back (status, model and instructions are kept; recorded in the activity log).
- **For all employees at once**: `powershell -ExecutionPolicy Bypass -File .\scripts\agents-defaults.ps1` shows the differences; add `-Apply` to restore them.

## 4. Run

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1
```

Two windows open: the API on port 8000 and the web app on port 3000. Stop them with Ctrl+C or by closing the windows.

Manual alternative (two terminals):

```powershell
# terminal 1
cd apps\api; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# terminal 2
cd apps\web; npm run dev
```

## 5. Test

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| "running scripts is disabled on this system" | Use the `powershell -ExecutionPolicy Bypass -File ...` form shown above. |
| Page shows **Backend API: Not reachable** | The API window is closed or crashed; read its last lines, then run `dev.ps1 -Only api`. |
| Page shows **Database: Unavailable** | PostgreSQL not running (`Get-Service postgresql*`), or wrong password in `DATABASE_URL`. |
| **Database contents** says the schema is not up to date / not created | Run `scripts\db-init.ps1`. |
| `db-init` prints `password authentication failed` | Fix the password in `DATABASE_URL` in `.env`. |
| Signed in, but the page still says **Sign in** | Open the app at `http://localhost:3000`, not `127.0.0.1:3000`. |
| "Too many failed attempts" | Wait 15 minutes, or run `scripts\set-password.ps1`. |
| Port 3000 or 8000 already in use | Close the old API/Web windows, or find the process: `Get-NetTCPConnection -LocalPort 8000`. |
| `python` opens the Microsoft Store | Install Python with winget (above) and open a new window. |
| **Replies**: "The mail server refused the sign-in" | Turn on IMAP in Gmail's settings; `SMTP_PASSWORD` must be the app password. Test with `scripts\inbox-test.ps1`. |
| AI test: **Can't reach the provider** (`ai_unreachable`) | FreeLLMAPI is not running: open it from the Start menu (tray icon). Check `AI_BASE_URL` (desktop app: `http://127.0.0.1:31415/v1`). |
| AI test: **The provider refused the key** (`ai_auth_failed`) | `AI_API_KEY` must be the unified key from the tray icon (`freellmapi-...`), not a Groq/Google key. Restart `dev.ps1` after editing `.env`. |
| AI test: **All free providers are busy** (`ai_rate_limited`) | No working provider key in FreeLLMAPI, or their free quota is used up: add a key on its Keys page or try later. |

## Working copy and GitHub

GitHub (`primebitweb/PrimeBitWeb`) is the single source of truth.

- Work only in the folder created with `git clone`. Check a folder with `git remote -v`: it must show `https://github.com/primebitweb/PrimeBitWeb.git`.
- Any older copy made by downloading or uploading files is **not** linked to GitHub. Rename it (e.g. `PrimeBitWeb-old`) and keep it only as a backup.
- Before testing a new phase: `git pull` (or `git fetch origin; git checkout <phase-branch>`).
- Each phase is developed on its own branch (`phase-N/...`) and merged into `main` after approval.
- Only one assistant/tool should change the code at a time, to avoid conflicts.
