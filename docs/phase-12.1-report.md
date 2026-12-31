# Phase 12.1 report — AI employees take on tasks

## Objective

The CEO asked for AI employees to work on the company's (overdue) tasks by department, each delivering an output the CEO sees and approves. 12.1 is the base: give a task to an AI employee, get the work as an output, review it.

## Implemented

- Migration 0027: `tasks.assignee_agent_id`; `task_outputs` (versions with status, the CEO's note for the version, review note, reviewer); `agent_tasks` kind `work_task` and `work_task_id`.
- `app/ai/work.py`:
  - output shape `WorkReport`: summary, deliverable type, the deliverable itself in Markdown, code drafts, assumptions, questions, next steps, risks, missing data;
  - a role text for each of the five employees;
  - word rules suggesting the employee (no AI);
  - a background queue, one output at a time per employee, that does not start during the emergency stop or while the AI is paused and goes back to the queue after a restart;
  - a notification `task.output_ready` (email and push follow the person's categories).
- Built-in tool `task.detail`: the task, its project and client (names and website only), subtasks, related tasks named in the title or description (e.g. "(TSK-0004)") with their approved outputs, and its own earlier versions with the CEO's notes.
- API:
  - `GET /tasks/{id}/outputs`;
  - `PUT /tasks/{id}/agent`;
  - `POST /tasks/{id}/outputs`;
  - `POST /tasks/{id}/outputs/{oid}/review` (approve, optionally closing the task; changes with a note → the same employee makes a new version; reject);
  - `POST /tasks/handout-overdue` (preview, give, give and start).
  - Task lists and details carry the AI employee and the latest output status.
- Web:
  - **AI employee** card on the task page, with a safe Markdown view;
  - the 🤖 employee and output status on the tasks list;
  - **Hand out overdue tasks** dialog.
- Docs: setup 3u, security, database, frontend, architecture, roadmap.

No new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 427 passed (new `test_task_outputs.py`: 5 — rules, output from the task with handed-over work and the CEO's note, review → new version → approve + close, overdue hand-out preview/apply/start, queue waits during the emergency stop and fails cleanly without AI) |
| Browser (11 checks, with a local test AI): hand-out preview (Youssef for the header, Karim for the client approval), give and start 2, output shown (Markdown table, code, questions), ask for changes → v2 with the note, approve and close, list badge, notifications, phone layout, no page errors | 11/11 |
| Migration 0026 → 0027 up / down / up, `alembic check` | clean |
| Upgrade check: copy at 0026 with existing tasks → `db-init.ps1` + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

## Known issues

- The quality of an output depends on the task's title and description: short tasks get assumptions and questions instead of invented details.
- Outputs are drafts. Sending a client message or applying code is still done by a person (or later through approvals).
- The rules suggest from words; a task with unusual wording goes to Nour, and the CEO can change it.
- Team leaders, department handoffs and new employees are the next parts (12.2–12.4).

## Next phase

12.2: a team leader per department, who hands out the department's tasks, follows up overdue ones daily and reports to the CEO.
