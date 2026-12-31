"""Phase 12.4: handoffs between departments — stage templates, the first department starts, approving a stage's output
hands the task to the next department (with the approved work), skip, remove, last stage closes the task."""

import pytest
from sqlalchemy import select

from app.ai import work
from app.api.v1 import task_stages
from app.core import stages as stg
from app.models import Agent, AuditLog, Department, Task, TaskOutput, TaskStage
from tests.conftest import needs_db
from tests.test_task_outputs import CEO, ORIGIN, VIEWER, Model, client, env, model, settings, task, url  # noqa: F401

pytestmark = needs_db
T = "/api/v1/tasks"


@pytest.fixture
def staged(env, monkeypatch):
    monkeypatch.setattr(task_stages, "kick", lambda e, s: env["kicks"].append(1))
    return env


def run_queue(e):
    return work.process_queue(e["eng"], e["s"])


def ready(c, tid):
    return next(o for o in c.get(f"{T}/{tid}/outputs").json()["outputs"] if o["status"] == "ready")


def test_templates_are_valid_and_listed(staged):
    tpls = stg.templates()
    assert {"website-project", "website-change", "client-proposal"} <= set(tpls)
    assert [s.department for s in tpls["website-project"].stages] == ["sales", "operations", "engineering", "engineering", "operations"]
    c = client(staged["s"])
    rows = {r["key"]: r for r in c.get("/api/v1/task-stage-templates").json()}
    assert rows["website-project"]["ready"] is True and rows["website-project"]["stages"][0]["department"]["key"] == "sales"


def test_handoff_through_the_stages(staged):
    db, s = staged["db"], staged["s"]
    c = client(s)
    t = task(c, "موقع جديد لمتجر الورد")
    r = c.put(f"{T}/{t['id']}/stages", json={"template": "website-project", "start": True}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    v = r.json()["stages"]
    assert v["current"] == 0 and [x["status"] for x in v["stages"]] == ["active"] + ["waiting"] * 4
    assert v["stages"][0]["agent"]["key"] == "sales-manager" and staged["kicks"] == [1]
    e = db.scalar(select(AuditLog).where(AuditLog.action == "task.stage_started"))
    assert e.actor_type == "agent" and e.actor_label == "Laila" and e.details["department"] == "sales"
    item = next(x for x in c.get(T).json()["items"] if x["id"] == t["id"])
    assert item["stage"]["number"] == 1 and item["stage"]["of"] == 5 and item["stage"]["department"]["key"] == "sales"
    assert item["status"] == "in_progress"
    # stage 1 output, approved → Operations (Karim) takes it and starts with Laila's approved work in DATA
    run_queue(staged)
    o = ready(c, t["id"])
    assert o["stage"]["position"] == 0
    Model.seen.clear()
    r = c.post(f"{T}/{t['id']}/outputs/{o['id']}/review", json={"decision": "approve"}, headers=ORIGIN).json()
    assert r["stages"]["current"] == 1 and r["agent"]["key"] == "project-manager"
    assert r["outputs"][0]["status"] == "queued" and r["outputs"][0]["stage"]["position"] == 1
    run_queue(staged)
    sent = Model.seen[-1]["messages"][-1]["content"]
    assert "previous_stages" in sent and "Project plan" in sent and "next_stage" in sent
    assert "خطة تنفيذ الهيدر" in sent           # stage 1's approved deliverable was handed over
    assert "deliver only that stage's part" in Model.seen[-1]["messages"][0]["content"] + sent
    db.expire_all()
    assert db.get(Task, t["id"]).status != "done"


def test_skip_remove_and_last_stage_closes(staged):
    db, s = staged["db"], staged["s"]
    c = client(s)
    t = task(c, "تعديل هيدر موقع العميل")
    c.put(f"{T}/{t['id']}/stages", json={"template": "website-change"}, headers=ORIGIN)
    assert c.put(f"{T}/{t['id']}/stages", json={"template": "website-change"}, headers=ORIGIN).json()["detail"]["code"] == "stages_already_set"
    assert staged["kicks"] == []                                    # not started: no AI
    r = c.post(f"{T}/{t['id']}/stages/skip", json={}, headers=ORIGIN).json()
    assert [x["status"] for x in r["stages"]["stages"]] == ["skipped", "active", "waiting"]
    c.post(f"{T}/{t['id']}/stages/skip", json={}, headers=ORIGIN)
    r = c.post(f"{T}/{t['id']}/outputs", json={}, headers=ORIGIN).json()
    assert r["agent"]["key"] == "project-manager"
    run_queue(staged)
    o = ready(c, t["id"])
    r = c.post(f"{T}/{t['id']}/outputs/{o['id']}/review", json={"decision": "approve", "close_task": True}, headers=ORIGIN).json()
    assert r["stages"]["finished"] is True and r["stages"]["current"] is None
    db.expire_all()
    assert db.get(Task, t["id"]).status == "done"
    # remove the stages of another task; outputs stay
    t2 = task(c, "موقع جديد للمكتبة")
    c.put(f"{T}/{t2['id']}/stages", json={"template": "website-project"}, headers=ORIGIN)
    assert c.delete(f"{T}/{t2['id']}/stages", headers=ORIGIN).json()["stages"] is None
    assert db.scalar(select(TaskStage).where(TaskStage.task_id == t2["id"])) is None


def test_changes_stay_in_the_stage_and_rules(staged):
    db, s = staged["db"], staged["s"]
    c = client(s)
    t = task(c, "عرض لعميل جديد")
    c.put(f"{T}/{t['id']}/stages", json={"template": "client-proposal", "start": True}, headers=ORIGIN)
    run_queue(staged)
    o = ready(c, t["id"])
    r = c.post(f"{T}/{t['id']}/outputs/{o['id']}/review", json={"decision": "changes", "note": "ركز على المتجر"}, headers=ORIGIN).json()
    assert r["stages"]["current"] == 0 and r["outputs"][0]["stage"]["position"] == 0       # same stage, new version
    run_queue(staged)
    o = ready(c, t["id"])
    r = c.post(f"{T}/{t['id']}/outputs/{o['id']}/review", json={"decision": "approve", "start_next": False}, headers=ORIGIN).json()
    assert r["stages"]["current"] == 1 and r["agent"]["key"] == "sales-manager" and all(x["status"] != "queued" for x in r["outputs"])
    # rules
    assert c.put(f"{T}/{t['id']}/stages", json={"template": "website-change"}, headers=ORIGIN).status_code == 409   # already set
    t3 = task(c, "مهمة")
    assert c.put(f"{T}/{t3['id']}/stages", json={"template": "nope"}, headers=ORIGIN).json()["detail"]["code"] == "unknown_stage_template"
    v = client(s, VIEWER)
    assert v.put(f"{T}/{t3['id']}/stages", json={"template": "website-change"}, headers=ORIGIN).status_code == 403
    assert v.get(f"{T}/{t['id']}/stages").json()["current"] == 1
    # a department with nobody active cannot be in a new task's stages
    db.query(Agent).filter(Agent.key == "project-manager").update({"status": "paused"})
    db.commit()
    r = c.put(f"{T}/{t3['id']}/stages", json={"template": "website-change"}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "stage_department_empty" and r.json()["detail"]["department"] == "operations"
    db.query(Agent).filter(Agent.key == "project-manager").update({"status": "active"})
    db.commit()
    assert db.scalar(select(TaskOutput).where(TaskOutput.stage_id.is_(None), TaskOutput.task_id == t["id"])) is None
    assert db.scalar(select(Department).where(Department.key == "sales")) is not None
