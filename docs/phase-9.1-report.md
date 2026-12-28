# Phase 9.1 report — AI employee 2 of 5: the Project Manager (Karim)

Date: 2026-12-28 · Branch: `phase-9/project-manager` (built on `phase-8/workflow-engine`, PR #20)

## Objective

Phase 9 adds the remaining four AI employees one at a time. Order chosen (lowest risk first):
1. **Project Manager**: works only on data already in the platform.
2. **Sales Manager**: the leads pipeline, and drafts that need approval.
3. **Sales Researcher**: needs public web research, and overlaps the Lead Generation Center, which must not start early.
4. **WordPress Developer**: touches client websites, so it comes last.

This sub-phase builds the Project Manager only. He:
- reviews projects (health, late work, blockers, who should take unassigned tasks);
- writes delivery plans;
- answers questions.

Plans stay drafts until a person adds them.

## Implemented

**Employee profiles** (`app/ai/runtime.py`). Each employee with a runtime declares:
- its task kinds;
- which tools each kind reads;
- its report schema.

The Executive Assistant is unchanged. Unsupported kinds are refused before anything reaches the model: `kind_not_supported`, `project_required` and `project_not_supported`.

**Tools** (read-only, `company.read`):
- `project.detail`: one project with its milestones and every task, what is late, and who works on it. Includes the client's name but no contact details.
- `team.workload`: each active person's open, overdue, due-this-week and urgent tasks, plus unassigned tasks. Names only.

**Token savings.** A task about one project reads only `project.detail` and `team.workload`. Only a review of all projects reads the company lists (`projects.overview`, `tasks.overview`).

**Report** (`ProjectReport`, accepts loose model output):
- summary and answer;
- project health (on_track / at_risk / off_track) with next steps;
- deadlines, blockers, and suggested owners for unassigned tasks;
- a plan (milestones → tasks with priority, date, owner and "done when");
- risks and missing data.

**Checks.**
- Codes the model mentions must exist in the data it received.
- **Suggested people must be in the team.** Unknown names are flagged and never assigned.
- Plan dates in a wrong format are dropped rather than guessed.

**Adding a plan to a project** (`POST /agents/{key}/tasks/{id}/apply-plan`):
- needs `agents.run`, `projects.manage` and `tasks.manage`;
- adds the chosen milestones after the existing ones, and creates their tasks with the planned owner (exact name match), priority, date and "done when";
- each task gets a `task.created` audit entry and the assignee is notified, like any new task;
- the plan records who added it, when, and the new task codes; a second attempt returns 409. Audit: `agent.plan_applied`.

**Database.** Migration `0014`:
- `agent_tasks` gets the kinds project_review and project_plan, and `project_id` (SET NULL);
- Karim gets his read tools, permissions and memory, only if nobody had changed him yet.

**Workflows.**
- A workflow step must be a kind its employee actually does. A plan can't be a workflow step, because it needs a chosen project.
- New built-in **Weekly projects review** (Sunday 10:00, **off**): one AI request; a notice to the owner, and a second notice only if projects are not on track.

**Screens.**
- Task buttons come from each employee.
- Project picker, with a hint about AI usage.
- New report sections: project health, blockers, suggested owners. Unknown people are shown in red with ⚠.
- Plan card with milestone checkboxes and "Add … to the project", then the record of who added it.
- History rows show the project code.
- Arabic and English.

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest`: 335 tests (8 new for the Project Manager; catalog, runtime, seed and route tests updated) | PASS 335/335 |
| 2 | Review of all projects: reads the company lists + workload, not `project.detail`; no client email or phone reaches the model; workload counts correct; "RED" → off_track; string items accepted; invented person and `TSK-9999` flagged | PASS |
| 3 | Review of one project: reads only `project.detail` + `team.workload`; the other project's code and tasks **are not sent**; overdue milestone and tasks counted | PASS |
| 4 | Rules: plan without project, unknown project, Nour asked for a plan, project on a daily brief, Karim asked for a daily brief → refused and **nothing sent to the model**; question about one project; viewer 403 | PASS |
| 5 | Plan: normalised (priority, bad date dropped, string task); "test ceo" matches "Test CEO"; nothing added by the AI itself | PASS |
| 6 | Add plan: viewer 403; bad milestone 422; 2 milestones added after the existing one; tasks with owner, priority and date; unknown owner unassigned; "done when" + task code in the description; second time 409; audit entries | PASS |
| 7 | Workflows: wrong kind for the employee refused; weekly projects review run → succeeded with **one AI request**, 2 notices (the second lists the project at risk) | PASS |
| 8 | Migration 0014 down (Karim tasks removed, Nour's kept) → up again | PASS |
| 9 | ESLint, `tsc`, `next build` | PASS |
| 10 | Browser, 20 checks: Karim's own buttons; plan needs a project; review shows health, blockers, owners, invented person ⚠ and the checks; one-project plan reads only 2 tools; untick a milestone → "add 2 milestones and 3 tasks"; added once; the project and the tasks list show them; history shows PRJ code; Nour unchanged; workflow listed; English dialog; 390 px with no sideways scroll; no page errors | PASS 20/20 |
| 11 | Upgrade from Phase 8 with data (0013 → 0014): Karim's tools set, the new workflow added (off), data kept; `test.ps1` "All checks passed" | PASS |

Found and fixed while testing:
- Nour's report screen would have crashed on a report without her sections; TypeScript caught it.
- The arrow between a task and its suggested owner pointed the wrong way in Arabic.
- A database rule "a plan needs a project" would have blocked deleting a project. The rule now lives in the API.

## Known issues

- **A real run with FreeLLMAPI on the CEO's PC is still to do.** The tests used a local stand-in.
- Tasks have no link to a milestone in the data model, so a planned task names its milestone in its description.
- An owner is matched by exact name (case ignored). A nickname from the model leaves the task unassigned, and the report says so.
- Next: 9.2 Sales Manager.
