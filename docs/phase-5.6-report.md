# Phase 5.6 report — Tasks and Subtasks

Date: 2026-12-25 · Branch: `phase-5/tasks`

## Objective

Track the work itself: tasks inside projects or on their own, one level of subtasks, an assignee, a status, a priority and a due date — with "My tasks", a board, permissions, validation and full history.

## Implemented

Database — migration `0008`:
- `tasks`: readable number from a database sequence (`TSK-0001`, never reused), title, details, project (deleted with the project; empty = not in a project), parent task (subtasks are deleted with their parent), assignee, status (to do, in progress, in review, done), priority (urgent, high, normal, low), due date, completion time (set exactly when done), position among siblings, creator.
- Permissions `tasks.read` (CEO, viewer) and `tasks.manage` (CEO), added by `db-init`.

API (`app/api/v1/tasks.py`): list (top-level by default; search by title or `TSK-0001`; status — one, several or open; project or "not in a project"; assignee — a person, "me" or nobody; priority; overdue / today / next 7 days; sort by nearest date (done last), priority, newest, title; paging), summary (everyone or `mine=true`), detail with subtasks, create, update, delete.
- Rules: one level of subtasks (`subtask_depth`); a subtask always takes its parent's project and cannot change it (`subtask_follows_parent`); moving a task to another project moves its subtasks; no new tasks in a cancelled project; assignee must be an active user; up to 50 subtasks.
- Audit: `task.created`, `task.updated`, `task.status_changed`, `task.assigned`, `task.deleted` (number of subtasks deleted).
- Dashboard summary: `my_tasks` block for the signed-in person (open, overdue, due today, next 5).

Interface:
- Sidebar "Tasks". "My tasks" / "All tasks"; list or board (one column per status); change a task's status straight from its row or card (a list, so it works with a keyboard and on phones — no drag and drop); filters and sort; paging in the list.
- Task page: status buttons (marking done with open subtasks asks first), details (project link, assignee, due date with "Overdue", priority), description, subtasks (tick appears immediately, add, open, remove), link back to the parent on a subtask's page, history.
- New/edit dialog: title, project search (active projects), assignee with "Assign to me", due date, priority, status, details; a subtask's form has no project choice.
- Project page: "Tasks" card with status change and "New task" with the project already chosen.
- Dashboard: "My open tasks" KPI (overdue · today) and "My next tasks" card.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error` — 225 tests (17 new for tasks) | PASS 225/225 |
| 2 | Create task (cleaning, TSK-0001, project, assignee, audit) and subtasks (take the parent's project even if another is sent), no sub-subtasks, subtask count and done count; 8 invalid inputs; cancelled project; inactive assignee | PASS |
| 3 | Status done ↔ in progress sets/clears completion time; `task.status_changed`, `task.assigned`, `task.updated` with exactly the changed fields; no change → no audit; required fields | PASS |
| 4 | Moving a task moves its subtasks (audited); a subtask cannot change project; moving out of a project | PASS |
| 5 | Filters (overdue, today, week, me, nobody, a person, project, not in a project, open, done, priority), sorting (done last, priority first), search by number, subtasks hidden unless asked, my summary vs everyone | PASS |
| 6 | Delete with subtasks; deleting a project deletes its tasks; permissions (viewer read-only, anonymous 401); dashboard block per person | PASS |
| 7 | Migration upgrade → downgrade → upgrade; numbering; `schema.sql` regenerated | PASS |
| 8 | ESLint, `tsc`, `next build` (task page: Partial Prerender) | PASS |
| 9 | Browser (Arabic): empty "My tasks"; create with project search + "Assign to me" + due today; 3 subtasks, tick one (1/3), remove one; status; done with open subtasks asks; subtask page shows its parent and no subtask section; subtask edit has no project choice; list mine / all / overdue / with done (done last); status change from a row; board counts and moving a card review → done; project page tasks card and new task with the project chosen; dashboard KPI and next tasks | PASS |
| 10 | Browser: English + dark, unknown task, delete with subtasks; mobile 390 px Arabic and English (list, board, task page, dashboard, project page, form) — no horizontal overflow; viewer sees only their own tasks in "My tasks", no edit/subtask form, disabled status, API PATCH 403; no console errors | PASS |
| 11 | Projects browser test re-run after the wording change | PASS |
| 12 | CEO's path: fresh clone of `main` (Phase 5.5, database 0007) + CEO, a client and a project → pull `phase-5/tasks` → db-init (0007 → 0008, +2 permissions, data kept) → `test.ps1` (225 passed, "All checks passed") | PASS |

Checked during testing: after opening a subtask from its parent, the parent's "add subtask" box still exists in the page but is hidden — Next.js keeps the previous page hidden for an instant "back"; on screen only the subtask's page shows (verified by visibility and by loading the page directly). Wording of "not done yet" messages improved ("لسه فيه مهام فرعية ما خلصتش (العدد: 1)").

## Known issues

- No drag and drop on the board; status changes from a list on each card.
- Only people can be assigned; a person without `tasks.manage` cannot update even their own task yet (a "own tasks" permission can be added when there are more roles).
- No comments or attachments on tasks, and no reminders yet (notifications are module 5.8).
