"""Phase 5.5: projects and milestones — CRUD, numbers, dates, status, progress, ordering, client protection, permissions, audit."""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Department, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/projects"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_projects") as u:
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
def acme(ceo):
    r = ceo.post("/api/v1/clients", json={"name": "Acme Stores"}, headers=ORIGIN)
    assert r.status_code == 201
    return r.json()


def last(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


def new(ceo, **kw):
    r = ceo.post(BASE, json={"name": "Project", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


TODAY = date.today()  # Cairo and the test machine agree except within 2h of midnight; dates below keep a margin of days


# ---------- create ----------

def test_create_full_project(ceo, db, acme):
    manager = str(db.scalar(select(User.id).where(User.email == CEO[0])))
    p = new(
        ceo, name="  Acme   WooCommerce store ", client_id=acme["id"], type="online_store", priority="high",
        description="New store with Paymob", start_date=str(TODAY), due_date=str(TODAY + timedelta(days=30)),
        budget="60000", currency="EGP", manager_user_id=manager, department_key="engineering",
        milestones=["Design", " Development ", "", "Launch"],
    )
    assert p["code"] == "PRJ-0001" and p["name"] == "Acme WooCommerce store" and p["client"]["name"] == "Acme Stores"
    assert p["status"] == "planning" and p["department"]["key"] == "engineering" and p["manager"]["email"] == CEO[0]
    assert [m["title"] for m in p["milestones"]] == ["Design", "Development", "Launch"] and p["progress"] == 0
    assert p["budget"] == "60000.00" and p["overdue"] is False and p["created_by"]["email"] == CEO[0]
    e = last(db, "project.created")
    assert e.details["code"] == "PRJ-0001" and e.details["milestones"] == ["Design", "Development", "Launch"]
    assert new(ceo, name="Internal: our own website")["code"] == "PRJ-0002"  # internal project, no client


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"name": ""}, 422, None),
        ({"name": "X", "status": "done"}, 422, None),
        ({"name": "X", "type": "app"}, 422, None),
        ({"name": "X", "priority": "asap"}, 422, None),
        ({"name": "X", "budget": "-1"}, 422, None),
        ({"name": "X", "budget": "1.005"}, 422, None),
        ({"name": "X", "currency": "BTC"}, 422, None),
        ({"name": "X", "start_date": "2027-02-01", "due_date": "2027-01-01"}, 422, "due_before_start"),
        ({"name": "X", "client_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_client"),
        ({"name": "X", "manager_user_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_manager"),
        ({"name": "X", "department_key": "nope"}, 422, "invalid_department"),
        ({"name": "X", "milestones": ["x" * 201]}, 422, "invalid_milestones"),
        ({"name": "X", "milestones": [f"m{i}" for i in range(51)]}, 422, "invalid_milestones"),
    ],
)
def test_create_validation(ceo, body, status, code):
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


def test_inactive_manager_and_department(ceo, db):
    viewer_id = db.scalar(select(User.id).where(User.email == VIEWER[0]))
    db.execute(update(User).where(User.id == viewer_id).values(is_active=False))
    db.execute(update(Department).where(Department.key == "marketing").values(is_active=False))
    db.commit()
    try:
        assert ceo.post(BASE, json={"name": "X", "manager_user_id": str(viewer_id)}, headers=ORIGIN).json()["detail"]["code"] == "invalid_manager"
        assert ceo.post(BASE, json={"name": "X", "department_key": "marketing"}, headers=ORIGIN).json()["detail"]["code"] == "department_inactive"
    finally:
        db.execute(update(User).where(User.id == viewer_id).values(is_active=True))
        db.execute(update(Department).where(Department.key == "marketing").values(is_active=True))
        db.commit()


# ---------- status / milestones / progress ----------

def test_status_completion_dates(ceo, db):
    p = new(ceo, name="Status Project")
    r = ceo.patch(f"{BASE}/{p['id']}", json={"status": "completed"}, headers=ORIGIN).json()
    assert r["status"] == "completed" and r["completed_at"] is not None
    assert last(db, "project.status_changed").details["changes"]["status"] == ["planning", "completed"]
    back = ceo.patch(f"{BASE}/{p['id']}", json={"status": "in_progress"}, headers=ORIGIN).json()
    assert back["completed_at"] is None


def test_milestones_progress_order_and_audit(ceo, db):
    p = new(ceo, name="Milestone Project", milestones=["One", "Two"])
    pid = p["id"]
    r = ceo.post(f"{BASE}/{pid}/milestones", json={"title": "Three", "due_date": str(TODAY - timedelta(days=3))}, headers=ORIGIN)
    assert r.status_code == 201 and [m["title"] for m in r.json()["milestones"]] == ["One", "Two", "Three"]
    three = r.json()["milestones"][2]
    assert three["overdue"] is True and three["position"] == 2
    one = r.json()["milestones"][0]
    d = ceo.patch(f"{BASE}/{pid}/milestones/{one['id']}", json={"done": True}, headers=ORIGIN).json()
    assert d["milestones_done"] == 1 and d["progress"] == 33 and d["milestones"][0]["done_at"] is not None
    assert last(db, "project.milestone_done").details["title"] == "One"
    d = ceo.patch(f"{BASE}/{pid}/milestones/{three['id']}", json={"done": True}, headers=ORIGIN).json()
    assert d["progress"] == 67 and d["milestones"][2]["overdue"] is False  # done milestones are never overdue
    d = ceo.patch(f"{BASE}/{pid}/milestones/{three['id']}", json={"move": "up"}, headers=ORIGIN).json()
    assert [m["title"] for m in d["milestones"]] == ["One", "Three", "Two"]
    assert last(db, "project.milestone_moved").details["moved"] == "up"
    d = ceo.patch(f"{BASE}/{pid}/milestones/{d['milestones'][0]['id']}", json={"move": "up"}, headers=ORIGIN).json()  # already first
    assert [m["title"] for m in d["milestones"]] == ["One", "Three", "Two"]
    d = ceo.patch(f"{BASE}/{pid}/milestones/{one['id']}", json={"done": False, "title": "One (redo)"}, headers=ORIGIN).json()
    assert d["milestones"][0]["title"] == "One (redo)" and d["milestones"][0]["done_at"] is None
    assert set(last(db, "project.milestone_updated").details["changes"]) == {"title", "done"}
    d = ceo.delete(f"{BASE}/{pid}/milestones/{three['id']}", headers=ORIGIN).json()
    assert [(m["title"], m["position"]) for m in d["milestones"]] == [("One (redo)", 0), ("Two", 1)] and d["progress"] == 0
    assert ceo.delete(f"{BASE}/{pid}/milestones/{three['id']}", headers=ORIGIN).status_code == 404
    assert ceo.patch(f"{BASE}/{pid}/milestones/{one['id']}", json={}, headers=ORIGIN).status_code == 422
    assert ceo.post(f"{BASE}/{pid}/milestones", json={"title": "  "}, headers=ORIGIN).status_code == 422
    other = new(ceo, name="Other Project")
    assert ceo.patch(f"{BASE}/{other['id']}/milestones/{one['id']}", json={"done": True}, headers=ORIGIN).status_code == 404


def test_no_milestones_means_no_progress(ceo):
    assert new(ceo, name="Bare Project")["progress"] is None


# ---------- list / summary ----------

def test_list_filters_sort_and_summary(ceo, acme):
    late = new(ceo, name="Late Project", status="in_progress", due_date=str(TODAY - timedelta(days=5)), client_id=acme["id"], priority="urgent")
    soon = new(ceo, name="Soon Project", status="review", due_date=str(TODAY + timedelta(days=3)), type="maintenance")
    done = new(ceo, name="Done Late Project", status="completed", due_date=str(TODAY - timedelta(days=10)))
    assert late["overdue"] is True and done["overdue"] is False  # completed projects are never overdue
    names = lambda **params: [x["name"] for x in ceo.get(BASE, params={"limit": 200, **params}).json()["items"]]  # noqa: E731
    assert names(due="overdue") == ["Late Project"]
    assert names(due="week") == ["Soon Project"]
    assert set(names(client_id=acme["id"])) == {"Acme WooCommerce store", "Late Project"}
    assert "Internal: our own website" in names(client_id="none")
    assert names(type="maintenance") == ["Soon Project"]
    assert "Done Late Project" not in names(status="active") and "Late Project" in names(status="active")
    assert set(names(status="completed")) == {"Done Late Project"}
    assert set(names(q="acme")) == {"Acme WooCommerce store", "Late Project"}  # by client name
    assert names(q="PRJ-0001") == ["Acme WooCommerce store"] and names(q="2") == ["Internal: our own website"]
    by_due = names(sort="due")
    assert by_due.index("Late Project") < by_due.index("Soon Project") < by_due.index("Done Late Project")  # closed last
    assert names(sort="priority")[0] == "Late Project"
    assert ceo.get(BASE, params={"status": "done"}).json()["detail"]["code"] == "invalid_status"
    assert ceo.get(BASE, params={"client_id": "x"}).status_code == 422
    s = ceo.get(f"{BASE}/summary").json()
    assert s["overdue"] == 1 and s["due_this_week"] == 1
    assert [x["name"] for x in s["due_soon"]][:2] == ["Late Project", "Soon Project"]
    assert s["active"] == sum(s["by_status"].get(k, 0) for k in ("planning", "in_progress", "on_hold", "review"))
    for x in (late, soon, done):
        ceo.patch(f"{BASE}/{x['id']}", json={"status": "cancelled"}, headers=ORIGIN)
        assert ceo.delete(f"{BASE}/{x['id']}", headers=ORIGIN).status_code == 204


# ---------- update / delete / client protection ----------

def test_update_validation_and_audit(ceo, db):
    p = new(ceo, name="Edit Project", start_date=str(TODAY), due_date=str(TODAY + timedelta(days=10)))
    r = ceo.patch(f"{BASE}/{p['id']}", json={"due_date": str(TODAY - timedelta(days=1))}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "due_before_start"
    r = ceo.patch(f"{BASE}/{p['id']}", json={"start_date": None, "due_date": str(TODAY - timedelta(days=1)), "budget": "1500.5", "currency": "USD"}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["budget"] == "1500.50"
    assert set(last(db, "project.updated").details["changes"]) == {"start_date", "due_date", "budget", "currency"}
    for body, code in [({"name": None}, "required"), ({"status": None}, "required"), ({"department_key": "nope"}, "invalid_department")]:
        rr = ceo.patch(f"{BASE}/{p['id']}", json=body, headers=ORIGIN)
        assert rr.status_code == 422 and rr.json()["detail"]["code"] == code
    db.expire_all()
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1))
    ceo.patch(f"{BASE}/{p['id']}", json={"name": "Edit Project"}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1)) == before
    assert ceo.get(f"{BASE}/not-a-uuid").status_code == 404


def test_delete_rules_keep_numbers(ceo, db):
    p = new(ceo, name="Delete Me", milestones=["a"])
    ceo.patch(f"{BASE}/{p['id']}", json={"status": "in_progress"}, headers=ORIGIN)
    r = ceo.delete(f"{BASE}/{p['id']}", headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "project_in_use"
    ceo.patch(f"{BASE}/{p['id']}", json={"status": "cancelled"}, headers=ORIGIN)
    assert ceo.delete(f"{BASE}/{p['id']}", headers=ORIGIN).status_code == 204
    assert last(db, "project.deleted").details["code"] == p["code"]
    nxt = new(ceo, name="After Delete")
    assert int(nxt["code"][4:]) == int(p["code"][4:]) + 1  # numbers are never reused


def test_client_with_projects_cannot_be_deleted(ceo, acme):
    r = ceo.delete(f"/api/v1/clients/{acme['id']}", headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "client_has_projects" and r.json()["detail"]["projects"] >= 1
    lonely = ceo.post("/api/v1/clients", json={"name": "No Projects Co"}, headers=ORIGIN).json()
    assert ceo.delete(f"/api/v1/clients/{lonely['id']}", headers=ORIGIN).status_code == 204


def test_permissions(url, ceo):
    p = new(ceo, name="Perm Project", milestones=["x"])
    v = client(url, VIEWER)
    assert v.get(BASE).status_code == 200 and v.get(f"{BASE}/{p['id']}").status_code == 200
    assert v.post(BASE, json={"name": "No"}, headers=ORIGIN).status_code == 403
    assert v.patch(f"{BASE}/{p['id']}", json={"status": "review"}, headers=ORIGIN).status_code == 403
    assert v.post(f"{BASE}/{p['id']}/milestones", json={"title": "x"}, headers=ORIGIN).status_code == 403
    assert v.patch(f"{BASE}/{p['id']}/milestones/{p['milestones'][0]['id']}", json={"done": True}, headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/{p['id']}", headers=ORIGIN).status_code == 403
    assert client(url).get(BASE).status_code == 401
    assert v.get("/api/v1/dashboard/summary").json()["projects"]["active"] >= 1


def test_dashboard_block(ceo):
    d = ceo.get("/api/v1/dashboard/summary").json()["projects"]
    s = ceo.get(f"{BASE}/summary").json()
    assert d["active"] == s["active"] and d["overdue"] == s["overdue"] and len(d["due_soon"]) == len(s["due_soon"])
    assert isinstance(datetime.fromisoformat(d["due_soon"][0]["updated_at"]) if d["due_soon"] else datetime.now(), datetime)
