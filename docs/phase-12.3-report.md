# Phase 12.3 report — A team leader per department

## Objective

The CEO asked for each department to have a team leader who is responsible for its employees, follows up their tasks and hands tasks out to them. Each department's lead AI employee now follows up the department's work every day, hands out its tasks within the team and sends the CEO one short report. This happens without the AI and without tokens unless he allows it.

## Implemented

- Migration 0029:
  - adds `departments.auto_assign` (default on) and `departments.auto_start` (default off);
  - sets the default team leaders where none was chosen: Nour (Executive), Laila (Sales), Karim (Operations), Youssef (Engineering).
  - The seed does the same on a new database and works on an older schema too.
- `app/core/team_leads.py` (rules, no AI):
  - A department's tasks are those its AI employees work on, plus unassigned tasks whose words point to it.
  - The follow-up hands the unassigned ones that are overdue or due within 2 days to the right team member. The leader takes any that match nobody. At most 20 per run.
  - Each assignment is audited as the team leader.
  - When "starts work by itself" is on, the follow-up asks for outputs on overdue tasks that have none yet. At most 3 per department per run, and never during the emergency stop or while the AI is paused.
  - The report lists what is overdue, waiting for review, failed, being worked on, or has nobody on it.
- API:
  - `GET /departments/{key}/team` looks without changing anything (`tasks.read`).
  - `PUT /departments/{key}/team` sets the leader and the two switches (`departments.manage`). The leader must be an active AI employee of the department.
  - `POST /departments/{key}/followup` (`tasks.manage`, plus `agents.run` when starting is on).
- Workflow step `team_leads` (needs the owner to have `tasks.manage`).
- Seeded workflow "Team leaders' daily follow-up" (`team-leads-daily`):
  - runs daily at 08:40 and is off until the CEO turns it on;
  - notifies the CEO only when something needs attention.
- Web:
  - a "Team leader & follow-up" card on the department page, with:
    - a leader picker;
    - the team;
    - the two switches, with a note about tokens;
    - the task lists, with links;
    - **Follow up now** and its result;
  - the workflow page and run page describe the new step;
  - "Lead AI employee" is renamed "Team leader".
- Docs: setup 3w, security, database, architecture, frontend, roadmap (12.3 done, 12.4 next), README.

No new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 437 passed (new `test_team_leads.py`: 4; daily workflow run in `test_workflows.py`; the department edit test now starts from the default leader) |
| Browser 12.3 (19 checks) | 19/19 |
| Migration 0028 → 0029, down / up, `alembic check` | clean |
| Upgrade check: copy at 0028 → `db-init.ps1` (leaders set, workflow added) + `test.ps1` | "All checks passed" |
| Browser 12.1 again (regression) | 11/11 |
| `tsc`, `eslint`, `next build` | clean |

The browser checks covered:
- the default leader, and that looking changes nothing;
- the late tasks handed out (not the one due later);
- the audit entry recorded as the leader;
- no AI used while starting is off;
- with starting on, outputs made and listed as waiting for review;
- the department history;
- the daily workflow (Laila took the quotation task, and the CEO got the report);
- the workflow page;
- a viewer sees no controls;
- the phone layout;
- no page errors.

## Known issues

- The department of an unassigned task is guessed from its words (same rules as the 12.1 hand-out). A task with no clear words stays in "nobody on it" until the CEO assigns it.
- Engineering has one AI employee (Youssef), so he is both its leader and its only member until 12.5 adds more.
- Departments with no active AI employees (Marketing, Support, Finance/HR/Admin) have no leader yet.

## Next phase

12.4: handoffs between departments. Tasks will follow stage templates (e.g. Sales → Operations → Engineering → Review → Delivery). When the CEO approves a stage's output, the task moves to the next department, whose leader assigns it.
