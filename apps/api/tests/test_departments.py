"""Phase 5 / Departments: CRUD, validation, permissions, safe deletion, audit."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AuditLog, Department, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/departments"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_depts") as u:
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


@pytest.fixture
def ceo(url):
    return client(url, CEO)


def audit_for(db, action, key):
    db.expire_all()
    return db.scalar(
        select(AuditLog).where(AuditLog.action == action, AuditLog.details["key"].astext == key).order_by(AuditLog.occurred_at.desc())
    ) or db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc()))


# ---------- read ----------

def test_list_and_detail(ceo):
    items = ceo.get(BASE).json()
    assert [d["key"] for d in items][:3] == ["executive", "sales", "operations"]
    sales = next(d for d in items if d["key"] == "sales")
    assert sales["agent_count"] == 2 and sales["name_ar"] == "المبيعات وتطوير الأعمال" and sales["manager"] is None
    detail = ceo.get(f"{BASE}/sales").json()
    assert {a["key"] for a in detail["agents"]} == {"sales-researcher", "sales-manager"}
    assert ceo.get(f"{BASE}/nope").status_code == 404


def test_search(ceo):
    assert [d["key"] for d in ceo.get(BASE, params={"q": "market"}).json()] == ["marketing"]
    assert [d["key"] for d in ceo.get(BASE, params={"q": "التسويق"}).json()] == ["marketing"]


def test_viewer_can_read_but_not_change(url):
    v = client(url, VIEWER)
    assert v.get(BASE).status_code == 200
    assert v.post(BASE, json={"name_en": "X Dept", "name_ar": "قسم س"}, headers=ORIGIN).status_code == 403
    assert v.patch(f"{BASE}/marketing", json={"is_active": False}, headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/marketing", headers=ORIGIN).status_code == 403


def test_anonymous_gets_401(url):
    c = client(url)
    assert c.get(BASE).status_code == 401
    assert c.post(BASE, json={"name_en": "X", "name_ar": "س"}, headers=ORIGIN).status_code == 401


# ---------- create ----------

def test_create_department_with_generated_key_and_audit(ceo, db):
    r = ceo.post(BASE, json={"name_en": "  Quality Assurance ", "name_ar": "ضمان الجودة", "description": "QA for every delivery"}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["key"] == "quality-assurance" and d["name_en"] == "Quality Assurance" and d["is_active"] is True
    assert d["sort_order"] == 8 and d["agent_count"] == 0
    e = audit_for(db, "department.created", "quality-assurance")
    assert e.actor_label == CEO[0] and e.entity_type == "department" and e.details["name_ar"] == "ضمان الجودة"


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"name_en": "", "name_ar": "س"}, 422, None),
        ({"name_en": "   ", "name_ar": "س"}, 422, None),
        ({"name_en": "Ok Name", "name_ar": "اسم", "key": "Bad Key"}, 422, "invalid_key"),
        ({"name_en": "Ok Name", "name_ar": "اسم", "key": "sales"}, 409, "key_taken"),
        ({"name_en": "MARKETING", "name_ar": "اسم جديد"}, 409, "name_taken"),
        ({"name_en": "Brand New", "name_ar": "التسويق"}, 409, "name_taken"),
        ({"name_en": "Ok Name", "name_ar": "اسم", "sort_order": -1}, 422, None),
        ({"name_en": "Ok Name", "name_ar": "اسم", "manager_user_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_manager"),
        ({"name_en": "123", "name_ar": "اسم"}, 422, "invalid_key"),
    ],
)
def test_create_validation(ceo, body, status, code):
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


# ---------- update ----------

def test_update_names_manager_and_head_agent(ceo, db):
    manager_id = str(db.scalar(select(User.id).where(User.email == CEO[0])))
    head = str(db.scalar(select(Agent.id).where(Agent.key == "sales-manager")))
    assert db.scalar(select(Department.head_agent_id).where(Department.key == "sales")) == uuid.UUID(head)   # default team leader (12.3)
    assert ceo.patch(f"{BASE}/sales", json={"head_agent_id": None}, headers=ORIGIN).status_code == 200
    r = ceo.patch(f"{BASE}/sales", json={"description": "Pipeline and proposals", "manager_user_id": manager_id, "head_agent_id": head}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["manager"]["email"] == CEO[0] and d["head_agent"]["key"] == "sales-manager"
    e = audit_for(db, "department.updated", "sales")
    assert set(e.details["changes"]) == {"description", "manager_user_id", "head_agent_id"}
    # clear both with explicit nulls
    d = ceo.patch(f"{BASE}/sales", json={"manager_user_id": None, "head_agent_id": None}, headers=ORIGIN).json()
    assert d["manager"] is None and d["head_agent"] is None


def test_head_agent_must_belong_to_department(ceo, db):
    other = str(db.scalar(select(Agent.id).where(Agent.key == "wordpress-developer")))
    r = ceo.patch(f"{BASE}/sales", json={"head_agent_id": other}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_head_agent"


def test_inactive_user_cannot_be_manager(ceo, db):
    db.execute(update(User).where(User.email == VIEWER[0]).values(is_active=False))
    db.commit()
    try:
        vid = str(db.scalar(select(User.id).where(User.email == VIEWER[0])))
        r = ceo.patch(f"{BASE}/marketing", json={"manager_user_id": vid}, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_manager"
    finally:
        db.execute(update(User).where(User.email == VIEWER[0]).values(is_active=True))
        db.commit()


def test_update_validation(ceo):
    assert ceo.patch(f"{BASE}/marketing", json={"name_en": None}, headers=ORIGIN).status_code == 422
    assert ceo.patch(f"{BASE}/marketing", json={"name_en": "Sales & Business Development"}, headers=ORIGIN).json()["detail"]["code"] == "name_taken"
    assert ceo.patch(f"{BASE}/missing", json={"description": "x"}, headers=ORIGIN).status_code == 404
    assert ceo.patch(f"{BASE}/marketing", json={"key": "renamed"}, headers=ORIGIN).status_code == 200  # key is ignored
    assert ceo.get(f"{BASE}/marketing").status_code == 200


def test_deactivate_and_activate_are_audited(ceo, db, url):
    assert ceo.patch(f"{BASE}/marketing", json={"is_active": False}, headers=ORIGIN).json()["is_active"] is False
    assert audit_for(db, "department.deactivated", "marketing") is not None
    assert "marketing" not in [d["key"] for d in ceo.get(BASE, params={"include_inactive": False}).json()]
    dash = ceo.get("/api/v1/dashboard/summary").json()
    assert {d["key"]: d["is_active"] for d in dash["departments"]}["marketing"] is False
    assert ceo.patch(f"{BASE}/marketing", json={"is_active": True}, headers=ORIGIN).json()["is_active"] is True
    assert audit_for(db, "department.activated", "marketing") is not None


def test_no_change_writes_no_audit(ceo, db):
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc()).limit(1))
    ceo.patch(f"{BASE}/support", json={"name_en": "Customer Support"}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc()).limit(1)) == before


# ---------- delete ----------

def test_department_with_employees_cannot_be_deleted(ceo):
    r = ceo.delete(f"{BASE}/sales", headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "department_not_empty"
    assert ceo.get(f"{BASE}/sales").status_code == 200


def test_generated_key_gets_a_number_when_taken(ceo):
    r = ceo.post(BASE, json={"name_en": "Sales!", "name_ar": "مبيعات أخرى"}, headers=ORIGIN)
    assert r.status_code == 201 and r.json()["key"] == "sales-2"
    assert ceo.delete(f"{BASE}/sales-2", headers=ORIGIN).status_code == 204


def test_delete_empty_department(ceo, db):
    assert ceo.post(BASE, json={"name_en": "Temporary", "name_ar": "مؤقت"}, headers=ORIGIN).status_code == 201
    assert ceo.delete(f"{BASE}/temporary", headers=ORIGIN).status_code == 204
    assert ceo.get(f"{BASE}/temporary").status_code == 404
    e = audit_for(db, "department.deleted", "temporary")
    assert e.details["name_ar"] == "مؤقت"


def test_department_history_via_audit_filter(ceo, db):
    dep_id = str(db.scalar(select(Department.id).where(Department.key == "marketing")))
    items = ceo.get("/api/v1/audit-logs", params={"entity_type": "department", "entity_id": dep_id}).json()["items"]
    assert items and all(i["entity_id"] == dep_id for i in items)
    assert {i["action"] for i in items} >= {"department.activated", "department.deactivated"}


def test_users_list_for_manager_choice(ceo, url):
    users = ceo.get("/api/v1/users", params={"active_only": True}).json()
    assert {u["email"] for u in users} == {CEO[0], VIEWER[0]}
    assert client(url).get("/api/v1/users").status_code == 401


def test_foreign_origin_cannot_change(ceo):
    r = ceo.patch(f"{BASE}/marketing", json={"is_active": False}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "origin_not_allowed"
