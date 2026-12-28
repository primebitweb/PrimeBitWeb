# Phase 8 report — Workflow engine

Date: 2026-12-28 · Branch: `phase-8/workflow-engine` (from `main` after PR #19)

## Objective

Let AI employees do repeated work on their own, step by step, with the CEO in control:
- schedules and background runs, with retries when the AI is busy;
- approval checkpoints a run waits on, and continues from after a restart;
- every step recorded (status, output, attempts, errors) and visible;
- the emergency stop holds everything;
- use AI tokens only where they are needed (CEO request, 2026-12-28 12:45).

## Implemented

**Engine.** LangGraph (`langgraph` 1.3.6 with the PostgreSQL checkpointer), as the master prompt specifies. Each run is a graph with one node per step, and its state is saved in PostgreSQL. LangGraph re-runs an interrupted step from its start, so each step first checks its own `workflow_run_steps` row: an approval is requested only once and a share is sent only once. The engine runs as a thread inside the API: no new service and no Docker. It checks every 15 seconds, and `WORKFLOW_WORKER=false` turns it off.

**Steps** (`app/workflows/definitions.py`, validated when seeded and when run):
- `agent_task`: gives a task to an AI employee (brief, weekly report or question). It can quote earlier steps with `{{steps.key.field}}`. `use_tools: false` sends no company data.
- `notify`: an in-app notice to the owner or to holders of a permission, written in English and Arabic.
- `approval`: creates an approval request from the run and waits (`interrupt`). Rejected, expired or withdrawn stops the run.
- `announce`: shares the approved message with the team after `consume_approval()`.
- `when`: a step can run only if an earlier result has something in it.

**Runs.**
- Statuses: queued, running, waiting_approval, waiting_retry, succeeded, failed, rejected, cancelled.
- Only one run of a workflow at a time.
- Schedules (company time) make one run per time slot. Times missed while the PC was off are not caught up.
- Retries come after 1, 5 and 15 minutes, and only for temporary failures (provider busy, timeout, unreachable, AI paused, emergency stop).
- After the last retry the run fails and the owner is notified. **Try again** continues from the step that failed.
- A run left "running" for 20 minutes (server stopped) is picked up again.
- During the emergency stop nothing starts, continues or is scheduled.

**Built-in workflows** (`ai/workflows/workflows.json`), seeded **switched off**:
- *Daily executive brief* (08:30): Nour's brief → notice to the CEO → a second notice only if decisions need him. **1 AI request.**
- *Weekly review* (Sunday 09:00): weekly report → a team message drafted from it without re-reading company data → **your approval** → shared with the team inside the platform. **2 AI requests.**

**Security.**
- New permissions `workflows.read` (CEO, viewer) and `workflows.manage` (CEO), 26 in total.
- Whoever turns a workflow on is its owner. Its AI steps need the owner's `agents.run`, checked again at every step.
- `team.announce` is a **workflow-only** approval action (risk low). People cannot request it, and it never leaves the platform.
- Approval requests show "workflow WFR-…" as requester and actor.
- Audit entries: on/off, schedule changes, run now, cancel and retry.

**Token savings** (all AI work, not only workflows). Measured on the same data, one brief request went from **12,669 to 7,693 characters (−39%)**:
- the format instruction went from 3,384 to 765 characters (a short shape instead of the full JSON schema);
- the data went from 5,669 to 3,318 characters (compact JSON, empty values dropped, technical log entries left out, activity limited to the top 15 counts and 12 events).

Workflows also spend tokens only where needed:
- a step that only rewrites the previous result reads no company data;
- a wrong answer from the model is not retried (only busy or unreachable is);
- a resumed or retried run never repeats a finished step.

**Screens.**
- `/workflows`: engine state, on/off, run now, schedule, next and last run, recent runs.
- `/workflows/[key]`: what each step does and how many AI requests a run makes, the schedule editor, owner and history.
- `/workflows/runs/[id]`: a live step timeline with outputs, attempts and errors, links to the AI report and the approval request, cancel and retry.
- Approvals: the low-risk label and the workflow as requester.
- Notifications: a "Workflows" category, and notices in the reader's language.
- Activity log: a "Workflows" filter.
- Everything in Arabic and English.

**Database.** Migration `0013`:
- new tables `workflows`, `workflow_runs` and `workflow_run_steps`;
- `approval_requests` gets the run as a possible requester, `team.announce`, and risk `low`.

LangGraph creates its own 4 checkpoint tables through `db-init`; Alembic ignores them. `schema.sql` was regenerated.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 327 tests (15 new for workflows; existing tests updated for 26 permissions, the new tables, routes, the notification category and the approval catalog) | PASS 327/327 |
| 2 | Definitions: duplicate keys, references to later steps, unknown employee, announce without an approval step, more than 20 steps → refused; templates and conditions | PASS |
| 3 | Daily run end to end: 2 notices, checkpoint saved in PostgreSQL | PASS |
| 4 | Weekly run: waits for approval; the drafting step received **no company data** (`DATA: {}`); the request comes from the workflow with risk low; after approval it resumes **without any new AI request**, the request becomes executed, and 2 people get the message | PASS |
| 5 | Rejected → run stops (`approval_rejected`); provider down → waiting_retry → retries used up → failed + owner notified → manual retry succeeds; invalid model output → **not retried** (2 AI requests in total) | PASS |
| 6 | One run at a time (409), cancel (pending approval withdrawn), emergency stop holds runs and schedules, owner without `agents.run`, one run per time slot, no catch-up before turning on | PASS |
| 7 | API: viewer can read but not run or change (403); `team.announce` refused for people (`workflow_only`) | PASS |
| 8 | Migration upgrade → downgrade → upgrade; models match the migration | PASS |
| 9 | ESLint, `tsc`, `next build` | PASS |
| 10 | Browser, 24 checks (engine on, stand-in AI server): <ul><li>list and Arabic schedule ("كل أحد الساعة 09:00")</li><li>turn on → next run; schedule edited and restored</li><li>run now → waits for approval after 2 steps → the request shows the workflow and "low risk" → approve → all 4 steps done, "sent to 3 people", report opens from the run</li><li>team message in notifications; daily brief by hand (3 steps); "Workflows" filter</li><li>the form never offers `team.announce`; English page; turn off; activity log labels; viewer read-only; no page errors</li></ul> | PASS 24/24 |
| 12 | **Real run on the CEO's PC** (2026-12-28, screenshots): WFR-0001 *Weekly review* at 13:38 finished ("خلص"), engine running (checks every 15 s); the daily brief turned on, next run Tuesday 29 Dec 08:30 | **PASS** |
| 11 | Upgrade path like the CEO's PC: fresh clone of `main` (0012), CEO and data → this branch → `setup.ps1` installs LangGraph → `db-init` (0013, +2 permissions, 2 workflows off, checkpoint tables, data kept) → `test.ps1` "All checks passed" | PASS |

Found and fixed while testing:
- Alembic wanted to drop LangGraph's tables. They are now excluded.
- The seed failed on a database that was not migrated yet. It now skips workflows there.
- `0013` named existing constraints wrongly on drop.
- Run errors such as "approval rejected" reused the approvals page's wording. They now have their own text.
- Arabic "كل الأحد" was changed to "كل أحد".
- The viewer role (read-only company data) had no access to workflows. It now has `workflows.read`.
- The schedule form's three fields overlapped in the narrow column on the CEO's screen; they are now one under the other.

## Known issues

- The engine runs inside the API, so schedules only run while `dev.ps1` is running and the PC is awake. A missed time is not caught up, on purpose.
- Workflows are defined in `ai/workflows/workflows.json`. There is no editor for new workflows yet; on/off and schedules are changed in the app.
- Only the Executive Assistant can do workflow steps until the other employees get a runtime (Phase 9).
- A step's AI task runs inside the engine. While it waits for the model (up to the AI timeout), other runs wait their turn.
