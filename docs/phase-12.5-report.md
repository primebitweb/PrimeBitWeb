# Phase 12.5 report — New AI employees for the empty departments

## Objective

Marketing, Support and Finance/HR/Admin had no AI employees, so they had no team leader and could not take part in handoffs. Each now has its first AI employee, built on the same work engine as the others: task outputs, questions, team leadership and stages.

## Implemented

- Three AI employees in `ai/employees/employees.json`, each with role instructions in `ai/prompts/`:
  - **Mariam (مريم), Marketing Specialist.** Social posts in Arabic and English, content calendars, campaigns, website copy, articles with SEO titles, case studies. She reads the services catalog and projects.
  - **Hassan (حسن), Customer Support Specialist.** Understands and sorts client requests (question, change, bug or new work), drafts replies, writes troubleshooting checklists and help articles. He reads projects, tasks and client counts.
  - **Mona (منى), Finance & Admin Assistant.** Payment reminder drafts, what is owed and what came in, and checklists for contracts, onboarding, hiring and admin. She reads real finance data.
- New tool **`finance.overview`** under the new agent permission **`finance.read`**. It returns:
  - issued unpaid invoices, overdue first, with the amount left and days late;
  - sent quotations, with their validity;
  - payments of the last 30 days by currency;
  - the number of drafts.

  It returns names, codes, amounts and dates only. It never returns email addresses, phone numbers or payment references.
- Each new employee:
  - answers the CEO's questions on its page;
  - delivers outputs on tasks:
    - Mariam's task outputs also read the services catalog;
    - Mona's also read `finance.overview`;
  - is its department's default team leader.
- Hand-out words, checked first: invoices or contracts → Mona; posts, content or campaigns → Mariam; enquiries, complaints or support → Hassan. An employee who is not active is skipped.
- New stage template **Client support request**: Support (understand and sort) → Engineering (fix) → Engineering (test) → Support (reply to the client).
- They are seeded as **drafts**, so they use no tokens until the CEO activates them. They have no external permissions, so publishing, contacting a client, sending or paying is not possible.
- No migration: the seed adds them on `db-init`.
- Web: labels for the new permission and the new tool.
- Docs: setup 3y, security, architecture, database, roadmap, README.

No new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 445 passed (new `test_new_employees.py`: 4; seed, dashboard and team leader tests updated for 8 employees) |
| Browser 12.5 (10 checks) | 10/10 |
| Browser 12.3 and 12.4 again (regression) | 19/19, 15/15 |
| Upgrade check: copy at 12.4 → `db-init.ps1` (3 employees added, leaders set) + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

The 10 browser checks covered:
- the three employees in the list;
- Mona's finance permission;
- Mariam answering a question with the services catalog in her data;
- Mariam as Marketing's team leader;
- a "follow up late invoices" task suggested to Mona, whose output received the real overdue invoice;
- a support request whose first stage went to Hassan, with no AI used;
- the phone layout;
- no page errors.

## Known issues

- The new employees' names and roles are sensible defaults. The CEO can rename them or change their instructions on their pages.
- Mona reads invoices, quotations and payments only. There are no expenses or salaries in the system yet.
- Hand-out words are simple rules. A task can be given to another employee by hand at any time.

## Next phase

13.1: finding new leads from permitted public sources, by country, city and industry, with campaigns and limits. The data provider will be researched and chosen with the CEO first.
