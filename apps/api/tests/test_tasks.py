"""Phase 5.6: tasks and subtasks — CRUD, numbers, subtask rules, project moves, my tasks, filters, permissions, audit."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Task, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/tasks"
TODAY = date.today()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_tasks") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def db(url):
    eng = create_engine(url)
    with Session(eng) as s:
        yield s
    eng.dispose()


def client(url, who=None):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    if who:
        assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(scope="module")
def ceo(url):
    return client(url, CEO)


@pytest.fixture(scope="module")
def ids(url, ceo):
    eng = create_engine(url)
    with Session(eng) as s:
        me = str(s.scalar(select(User.id).where(User.email == CEO[0])))
        viewer = str(s.scalar(select(User.id).where(User.email == VIEWER[0])))
    eng.dispose()
    p1 = ceo.post("/api/v1/projects", json={"name": "Store build"}, headers=ORIGIN).json()["id"]
    p2 = ceo.post("/api/v1/projects", json={"name": "Maintenance"}, headers=ORIGIN).json()["id"]
    return {"me": me, "viewer": viewer, "p1": p1, "p2": p2}


def last(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


def new(ceo, **kw):
    r = ceo.post(BASE, json={"title": "Task", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- create ----------

def test_create_task_and_subtasks(ceo, db, ids):
    t = new(ceo, title="  Build   checkout ", project_id=ids["p1"], assignee_user_id=ids["me"], priority="high",
            due_date=str(TODAY + timedelta(days=3)), description="Paymob + COD")
    assert t["code"] == "TSK-0001" and t["title"] == "Build checkout" and t["project"]["name"] == "Store build"
    assert t["assignee"]["email"] == CEO[0] and t["status"] == "todo" and t["subtasks"] == [] and t["created_by"]["email"] == CEO[0]
    assert last(db, "task.created").details["code"] == "TSK-0001"
    a = new(ceo, title="Paymob keys", parent_task_id=t["id"], project_id=ids["p2"])  # project ignored: follows parent
    b = new(ceo, title="Cash on delivery", parent_task_id=t["id"])
    assert a["project"]["id"] == ids["p1"] and a["parent"]["code"] == "TSK-0001"
    d = ceo.get(f"{BASE}/{t['id']}").json()
    assert [s["title"] for s in d["subtasks"]] == ["Paymob keys", "Cash on delivery"] and d["subtasks_total"] == 2
    r = ceo.post(BASE, json={"title": "Too deep", "parent_task_id": a["id"]}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "subtask_depth"
    ceo.patch(f"{BASE}/{b['id']}", json={"status": "done"}, headers=ORIGIN)
    assert ceo.get(f"{BASE}/{t['id']}").json()["subtasks_done"] == 1


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"title": ""}, 422, None),
        ({"title": "X", "status": "blocked"}, 422, None),
        ({"title": "X", "priority": "asap"}, 422, None),
        ({"title": "X", "project_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_project"),
        ({"title": "X", "parent_task_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_parent"),
        ({"title": "X", "assignee_user_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_assignee"),
        ({"title": "X", "due_date": "not-a-date"}, 422, None),
        ({"title": "x" * 201}, 422, None),
    ],
)
def test_create_validation(ceo, body, status, code):
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


def test_cancelled_project_and_inactive_assignee(ceo, db, ids):
    p = ceo.post("/api/v1/projects", json={"name": "Dead project", "status": "cancelled"}, headers=ORIGIN).json()
    assert ceo.post(BASE, json={"title": "X", "project_id": p["id"]}, headers=ORIGIN).json()["detail"]["code"] == "project_cancelled"
    db.execute(update(User).where(User.id == ids["viewer"]).values(is_active=False))
    db.commit()
    try:
        assert ceo.post(BASE, json={"title": "X", "assignee_user_id": ids["viewer"]}, headers=ORIGIN).json()["detail"]["code"] == "invalid_assignee"
    finally:
        db.execute(update(User).where(User.id == ids["viewer"]).values(is_active=True))
        db.commit()


# ---------- update ----------

def test_status_assign_and_audit_actions(ceo, db, ids):
    t = new(ceo, title="Status task")
    r = ceo.patch(f"{BASE}/{t['id']}", json={"status": "done"}, headers=ORIGIN).json()
    assert r["status"] == "done" and r["completed_at"] is not None
    assert last(db, "task.status_changed").details["changes"]["status"] == ["todo", "done"]
    assert ceo.patch(f"{BASE}/{t['id']}", json={"status": "in_progress"}, headers=ORIGIN).json()["completed_at"] is None
    ceo.patch(f"{BASE}/{t['id']}", json={"assignee_user_id": ids["viewer"]}, headers=ORIGIN)
    assert last(db, "task.assigned").details["changes"]["assignee_user_id"] == [None, ids["viewer"]]
    ceo.patch(f"{BASE}/{t['id']}", json={"title": "Status task 2", "priority": "urgent"}, headers=ORIGIN)
    assert set(last(db, "task.updated").details["changes"]) == {"title", "priority"}
    db.expire_all()
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1))
    ceo.patch(f"{BASE}/{t['id']}", json={"title": "Status task 2"}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1)) == before
    for body, code in [({"title": None}, "required"), ({"status": None}, "required"), ({"project_id": "00000000-0000-0000-0000-000000000000"}, "invalid_project")]:
        rr = ceo.patch(f"{BASE}/{t['id']}", json=body, headers=ORIGIN)
        assert rr.status_code == 422 and rr.json()["detail"]["code"] == code


def test_moving_a_task_moves_its_subtasks(ceo, db, ids):
    parent = new(ceo, title="Move me", project_id=ids["p1"])
    sub = new(ceo, title="Move me too", parent_task_id=parent["id"])
    r = ceo.patch(f"{BASE}/{parent['id']}", json={"project_id": ids["p2"]}, headers=ORIGIN)
    assert r.json()["project"]["id"] == ids["p2"]
    assert ceo.get(f"{BASE}/{sub['id']}").json()["project"]["id"] == ids["p2"]
    assert last(db, "task.updated").details["subtasks_moved"] == 1
    rr = ceo.patch(f"{BASE}/{sub['id']}", json={"project_id": ids["p1"]}, headers=ORIGIN)
    assert rr.status_code == 422 and rr.json()["detail"]["code"] == "subtask_follows_parent"
    assert ceo.patch(f"{BASE}/{parent['id']}", json={"project_id": None}, headers=ORIGIN).json()["project"] is None
    assert ceo.get(f"{BASE}/{sub['id']}").json()["project"] is None


# ---------- list / my tasks / summary ----------

def test_list_filters_my_tasks_and_summary(ceo, ids):
    overdue = new(ceo, title="FL overdue", assignee_user_id=ids["me"], due_date=str(TODAY - timedelta(days=2)), project_id=ids["p2"])
    today_t = new(ceo, title="FL today", assignee_user_id=ids["me"], due_date=str(TODAY), priority="urgent")
    later = new(ceo, title="FL later", assignee_user_id=ids["viewer"], due_date=str(TODAY + timedelta(days=5)))
    done = new(ceo, title="FL done", assignee_user_id=ids["me"], due_date=str(TODAY - timedelta(days=9)), status="done")
    nobody = new(ceo, title="FL nobody")
    assert overdue["overdue"] is True and done["overdue"] is False
    names = lambda **p: [x["title"] for x in ceo.get(BASE, params={"q": "FL ", "limit": 200, **p}).json()["items"]]  # noqa: E731
    assert names(due="overdue") == ["FL overdue"]
    assert names(due="today") == ["FL today"]
    assert names(due="week") == ["FL today", "FL later"]
    assert set(names(assignee="me")) == {"FL overdue", "FL today", "FL done"}
    assert names(assignee="none") == ["FL nobody"]
    assert names(assignee=ids["viewer"]) == ["FL later"]
    assert names(project_id=ids["p2"]) == ["FL overdue"]
    assert "FL overdue" not in names(project_id="none")
    assert names(status="done") == ["FL done"] and "FL done" not in names(status="open")
    assert names(priority="urgent") == ["FL today"]
    assert names(sort="due")[-1] == "FL done"  # done tasks last
    assert names(sort="priority")[0] == "FL today"
    assert [x["title"] for x in ceo.get(BASE, params={"q": overdue["code"]}).json()["items"]] == ["FL overdue"]
    # subtasks are hidden from the list unless asked for
    assert "Paymob keys" not in [x["title"] for x in ceo.get(BASE, params={"limit": 200}).json()["items"]]
    assert "Paymob keys" in [x["title"] for x in ceo.get(BASE, params={"limit": 200, "include_subtasks": True}).json()["items"]]
    assert ceo.get(BASE, params={"status": "blocked"}).json()["detail"]["code"] == "invalid_status"
    assert ceo.get(BASE, params={"assignee": "x"}).status_code == 422
    mine = ceo.get(f"{BASE}/summary", params={"mine": True}).json()
    assert mine["overdue"] >= 1 and mine["due_today"] == 1 and mine["next"][0]["title"] == "FL overdue"
    everyone = ceo.get(f"{BASE}/summary").json()
    assert everyone["open"] >= mine["open"]
    for x in (overdue, today_t, later, done, nobody):
        ceo.delete(f"{BASE}/{x['id']}", headers=ORIGIN)


# ---------- delete / project cascade / permissions / dashboard ----------

def test_delete_with_subtasks(ceo, db):
    parent = new(ceo, title="Delete parent")
    new(ceo, title="Delete child", parent_task_id=parent["id"])
    assert ceo.delete(f"{BASE}/{parent['id']}", headers=ORIGIN).status_code == 204
    assert last(db, "task.deleted").details["subtasks_deleted"] == 1
    db.expire_all()
    assert db.scalar(select(Task).where(Task.title == "Delete child")) is None
    assert ceo.delete(f"{BASE}/{parent['id']}", headers=ORIGIN).status_code == 404


def test_deleting_project_deletes_its_tasks(ceo, db):
    p = ceo.post("/api/v1/projects", json={"name": "Short project"}, headers=ORIGIN).json()
    new(ceo, title="Short task", project_id=p["id"])
    assert ceo.delete(f"/api/v1/projects/{p['id']}", headers=ORIGIN).status_code == 204
    db.expire_all()
    assert db.scalar(select(Task).where(Task.title == "Short task")) is None


def test_permissions(url, ceo):
    t = new(ceo, title="Perm task")
    v = client(url, VIEWER)
    assert v.get(BASE).status_code == 200 and v.get(f"{BASE}/{t['id']}").status_code == 200
    assert v.post(BASE, json={"title": "No"}, headers=ORIGIN).status_code == 403
    assert v.patch(f"{BASE}/{t['id']}", json={"status": "done"}, headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/{t['id']}", headers=ORIGIN).status_code == 403
    assert client(url).get(BASE).status_code == 401
    assert ceo.get(f"{BASE}/not-a-uuid").status_code == 404


def test_dashboard_my_tasks(ceo, url, ids):
    t = new(ceo, title="Dash task", assignee_user_id=ids["me"], due_date=str(TODAY))
    d = ceo.get("/api/v1/dashboard/summary").json()["my_tasks"]
    s = ceo.get(f"{BASE}/summary", params={"mine": True}).json()
    assert d["open"] == s["open"] and d["due_today"] == s["due_today"] >= 1
    v = client(url, VIEWER)  # the viewer's block counts only tasks assigned to the viewer
    assert v.get("/api/v1/dashboard/summary").json()["my_tasks"]["open"] == v.get(f"{BASE}/summary", params={"mine": True}).json()["open"] == 1
    ceo.delete(f"{BASE}/{t['id']}", headers=ORIGIN)
