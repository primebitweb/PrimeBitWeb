# Phase 12.4 report — Handoffs between departments

## Objective

The CEO asked that every department hand work on to the next one, according to the task's stage. A task can now follow stages, for example Sales → Operations → Engineering → Review → Delivery. Each stage belongs to a department, and that department's team leader gives the work to the right AI employee. When the CEO approves a stage's output, the task moves to the next department together with all the approved work so far.

## Implemented

**Database (migration 0030)**
- New table `task_stages`. A task can have only one active stage, enforced by a constraint.
- `task_outputs.stage_id` records which stage each output belongs to.
- `tasks.stage_template` records which template the task follows.

**Templates (`ai/stages/templates.json`)**
- **New website project**: Sales (scope and quotation draft) → Operations (plan) → Engineering (build) → Engineering (test) → Operations (delivery).
- **Change or fix on a client website**: build → test → delivery.
- **Proposal for a new client**: research → proposal → kickoff plan.
- When stages are set, they are copied onto the task. Editing a template later never changes a task that has already started.

**Handoff logic (`app/core/stages.py`)**
- Setting stages starts the first one. Each stage goes to:
  - the template's named AI employee, if there is one;
  - otherwise the employee the team leader picks.
- A department with no active AI employee cannot be part of a new task's stages.
- Approving the current stage's output finishes that stage and starts the next one.
  - By default, the next department's output is requested at once (`start_next`). The CEO can untick this, so no tokens are used until he starts it.
- Sending an output back stays in the same stage.
- Skip and remove are available.
- On the last stage, the approval can close the task.
- Every handoff is audited. A stage start is recorded under the receiving team leader's name.

**What the AI employee receives**
- `task.detail` gives the current `stage` (what it must deliver), `previous_stages` with their approved outputs, and `next_stage`.
- `earlier_versions` covers this stage only.
- The work prompt tells the employee to deliver only its own stage's part.

**API**
- `GET /task-stage-templates`
- `GET/PUT/DELETE /tasks/{id}/stages`
- `POST /tasks/{id}/stages/skip`
- The review endpoint has a new field, `start_next`.
- Task lists carry `stage`, and outputs carry their stage.

**Web**
- In the AI employee card:
  - a "Move it between departments…" option, with the template's department chain;
  - the stages shown as cards;
  - skip and remove buttons;
  - **"Approve and hand to <department>"** for stage outputs;
  - each output version shows which stage it belongs to.
- Task lists show a "stage n/m · department" badge.

**Docs**
- setup 3x, security, database, architecture, frontend, roadmap (12.4 done, 12.5 next), README.

No new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 441 passed (new `test_task_stages.py`: 4) |
| Browser 12.4 (15 checks) | 15/15 |
| Browser 12.1 and 12.3 again (regression) | 11/11, 19/19 |
| Migration 0029 → 0030, down / up, `alembic check` | clean |
| Upgrade check: copy at 0029 → `db-init.ps1` + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

The 15 browser checks covered:
- the template's 5 stages;
- Sales starting with Laila;
- the output marked as stage 1;
- "hand to Operations";
- Karim taking stage 2 and receiving Sales' approved scope;
- the next stage not starting when unticked;
- the list badge "3/5 · Engineering";
- skipped stages;
- the last stage closing the task;
- the history;
- the handoff audited under the team leader's name;
- the phone layout;
- no page errors.

## Known issues

- The three templates are edited in the JSON file, not on a page.
- A task cannot be sent back to an earlier stage. The CEO can send the current output back with a note, or remove the stages and set them again.
- Stages are for main tasks only, not subtasks.
- Marketing, Support and Finance/HR/Admin have no AI employees, so they can't be used in stages until 12.5.

## Next phase

12.5: new AI employees for the empty departments (Marketing, Support, Finance/HR/Admin). They will be chosen from the company's real tasks and added one at a time.
