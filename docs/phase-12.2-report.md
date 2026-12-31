# Phase 12.2 report — Projects follow their tasks

## Objective

The CEO asked that projects be linked to tasks the same way, and that whatever finishes is reflected correctly. Projects, milestones and tasks now move together, and a project's tasks can be handed to AI employees.

## Implemented

- Migration 0028:
  - adds `tasks.milestone_id`;
  - links existing plan tasks to their milestones;
  - aligns milestones that have tasks.
- `app/core/project_sync.py`, run after every task change (create, edit, status, move, delete, and an AI output approved with "close the task"):
  - a milestone that has tasks is done when all its tasks are, and reopens if one of them reopens;
  - a project in "planning" moves to "in progress" when work starts on one of its tasks;
  - when every task and milestone is done, a `project.ready_to_close` notification goes out, but the project never closes by itself;
  - every automatic change is audited, with what caused it.
- Projects API:
  - progress comes from tasks (from milestones when a project has no tasks), with `progress_basis` and task counts;
  - each milestone shows its task counts and `follows_tasks`;
  - ticking a milestone that follows its tasks by hand is refused.
- Tasks API:
  - `milestone_id` must be one of the project's own milestones;
  - moving a task to another project clears its milestone;
  - each task item carries its milestone.
- Karim's applied plans link each task to its milestone, and his `project.detail` shows each task's milestone.
- `handout-overdue` takes `project_id`, which hands out a project's open tasks, overdue or not.
- Web:
  - a milestone picker in the task form;
  - milestone names on tasks;
  - the project page shows:
    - a progress caption;
    - milestone task counts, with their boxes locked;
    - a "ready to close" bar and a warning when a completed project still has open tasks;
    - project hand-out;
    - "automatic" markers in the history;
    - progress that refreshes when task statuses change.
  - Missing activity labels from 12.1 were added.
- Docs: setup 3v, database, architecture, frontend, security, roadmap (12.2 inserted; team leaders → 12.3, handoffs → 12.4, new employees → 12.5), README.

No new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 432 passed (new `test_project_sync.py`: 5; Karim's apply-plan test checks the milestone links) |
| Browser 12.2 (11 checks): progress from tasks, milestone ticks itself, planning → in progress, milestones done by tasks, ready-to-close notification and bar, automatic history, closed by the CEO, milestone picker, project hand-out, phone layout, no page errors | 11/11 |
| Browser 12.1 again (regression) | 11/11 |
| Migration 0027 → 0028 with plan tasks (links made, milestones aligned), down / up, `alembic check` | clean |
| Upgrade check: copy at 0027 → `db-init.ps1` + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

## Known issues

- After the upgrade, a milestone that was ticked by hand but has open plan tasks becomes not done, because it now follows its tasks.
- Progress counts top-level tasks equally. It doesn't weigh them by size.
- Only plan tasks are linked automatically; older hand-made tasks need their milestone chosen in the form.

## Next phase

12.3: a team leader per department, who hands out the department's tasks, follows up overdue ones daily and reports to the CEO.
