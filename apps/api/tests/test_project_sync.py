"""Phase 12.2: projects follow their tasks — milestones done by their tasks, planning → in progress, "ready to close",
progress from tasks, a project's open tasks handed to AI employees."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Notification, Project, Task, TaskOutput
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_project_sync") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def db(url):
    eng = create_engine(url)
    with Session(eng) as s:
        for m in (TaskOutput, Notification, Task, Project):
            s.execute(delete(m))
        s.commit()
        yield s
    eng.dispose()


@pytest.fixture(scope="module")
def c(url):
    c = TestClient(create_app(Settings(app_env="test", database_url=url, workflow_worker=False)))
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 200
    return c


def project(c, **kw):
    r = c.post("/api/v1/projects", json={"name": "Re-New Design", "status": "planning", "milestones": ["Design", "Launch"], **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def task(c, **kw):
    r = c.post("/api/v1/tasks", json={"title": "Task", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def patch(c, t, **kw):
    r = c.patch(f"/api/v1/tasks/{t['id']}", json=kw, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


def test_milestones_follow_their_tasks_and_project_starts(c, db):
    p = project(c)
    design, launch = p["milestones"]
    other = project(c, name="Other")
    assert c.post("/api/v1/tasks", json={"title": "x", "project_id": p["id"], "milestone_id": other["milestones"][0]["id"]},
                  headers=ORIGIN).json()["detail"]["code"] == "invalid_task_milestone"
    a = task(c, title="Header design", project_id=p["id"], milestone_id=design["id"])
    b = task(c, title="Footer design", project_id=p["id"], milestone_id=design["id"])
    assert a["milestone"] == {"id": design["id"], "name": "Design"}
    # a milestone with tasks is not ticked by hand
    r = c.patch(f"/api/v1/projects/{p['id']}/milestones/{design['id']}", json={"done": True}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "milestone_follows_tasks"
    # work starts → the project leaves "planning"
    patch(c, a, status="in_progress")
    d = c.get(f"/api/v1/projects/{p['id']}").json()
    assert d["status"] == "in_progress" and d["progress"] == 0 and d["progress_basis"] == "tasks" and d["tasks_total"] == 2
    patch(c, a, status="done")
    d = c.get(f"/api/v1/projects/{p['id']}").json()
    assert d["progress"] == 50 and d["milestones"][0]["done"] is False and d["milestones"][0]["tasks_done"] == 1
    patch(c, b, status="done")
    d = c.get(f"/api/v1/projects/{p['id']}").json()
    assert d["milestones"][0]["done"] is True and d["milestones"][0]["follows_tasks"] is True and d["progress"] == 100
    # Launch has no tasks: still open, so the project is not "ready to close" yet
    assert db.scalar(select(Notification).where(Notification.type == "project.ready_to_close")) is None
    patch(c, b, status="in_progress")                                       # reopened → milestone reopens
    assert c.get(f"/api/v1/projects/{p['id']}").json()["milestones"][0]["done"] is False
    autos = [e.details for e in db.scalars(select(AuditLog).where(AuditLog.entity_id == p["id"], AuditLog.action.in_(
        ("project.milestone_done", "project.milestone_reopened", "project.status_changed"))))]
    assert all(x["automatic"] for x in autos) and {x.get("because") for x in autos} == {a["code"], b["code"]}


def test_ready_to_close_when_everything_is_done(c, db):
    p = project(c, milestones=["Build"], status="in_progress")
    m = p["milestones"][0]
    a = task(c, title="Build page", project_id=p["id"], milestone_id=m["id"])
    task(c, title="sub", parent_task_id=a["id"])                           # subtasks are not counted twice
    loose = task(c, title="Check links", project_id=p["id"])
    patch(c, a, status="done")
    assert db.scalar(select(Notification).where(Notification.type == "project.ready_to_close")) is None
    patch(c, loose, status="done")
    n = db.scalar(select(Notification).where(Notification.type == "project.ready_to_close"))
    assert n is not None and n.link == f"/projects/{p['id']}"
    d = c.get(f"/api/v1/projects/{p['id']}").json()
    assert d["status"] == "in_progress" and d["milestones"][0]["done"] and d["tasks_total"] == 2   # never closed by itself


def test_move_and_delete_keep_milestones_right(c, db):
    p = project(c, status="in_progress")
    design = p["milestones"][0]
    a = task(c, title="Done one", project_id=p["id"], milestone_id=design["id"], status="done")
    b = task(c, title="Open one", project_id=p["id"], milestone_id=design["id"])
    assert c.get(f"/api/v1/projects/{p['id']}").json()["milestones"][0]["done"] is False
    other = project(c, name="Elsewhere")
    moved = patch(c, b, project_id=other["id"])
    assert moved["milestone"] is None                                       # the old project's milestone no longer applies
    assert c.get(f"/api/v1/projects/{p['id']}").json()["milestones"][0]["done"] is True
    c2 = task(c, title="Another open", project_id=p["id"], milestone_id=design["id"])
    assert c.get(f"/api/v1/projects/{p['id']}").json()["milestones"][0]["done"] is False
    assert c.delete(f"/api/v1/tasks/{c2['id']}", headers=ORIGIN).status_code == 204
    assert c.get(f"/api/v1/projects/{p['id']}").json()["milestones"][0]["done"] is True
    assert a["status"] == "done"


def test_projects_without_tasks_keep_milestone_progress(c, db):
    p = project(c, milestones=["One", "Two"])
    c.patch(f"/api/v1/projects/{p['id']}/milestones/{p['milestones'][0]['id']}", json={"done": True}, headers=ORIGIN)
    d = c.get(f"/api/v1/projects/{p['id']}").json()
    assert d["progress"] == 50 and d["progress_basis"] == "milestones"
    item = next(x for x in c.get("/api/v1/projects", params={"limit": 100}).json()["items"] if x["id"] == p["id"])
    assert item["progress"] == 50 and item["tasks_total"] == 0


def test_handout_a_projects_open_tasks(c, db):
    p = project(c, status="in_progress")
    task(c, title="تنفيذ الهيدر", project_id=p["id"])                     # not overdue: still offered for the project
    task(c, title="الموافقة النهائية من العميل", project_id=p["id"])
    task(c, title="Elsewhere design")
    rows = c.post("/api/v1/tasks/handout-overdue", json={"project_id": p["id"]}, headers=ORIGIN).json()["tasks"]
    assert sorted(r["task"]["title"] for r in rows) == ["الموافقة النهائية من العميل", "تنفيذ الهيدر"]
