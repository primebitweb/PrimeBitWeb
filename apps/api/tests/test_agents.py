"""Phase 5.2: AI employees — CRUD, instructions, permissions catalog, status rules, moves, audit."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.ai.policy import SHARED_MARKER
from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AuditLog, Department
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/agents"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_agents") as u:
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


def last(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


# ---------- read ----------

def test_list_filters_and_detail(ceo):
    items = ceo.get(BASE).json()
    assert len(items) == 8 and items[0]["key"] == "executive-assistant"
    assert {a["key"] for a in ceo.get(BASE, params={"department": "sales"}).json()} == {"sales-researcher", "sales-manager"}
    assert [a["key"] for a in ceo.get(BASE, params={"q": "يوسف"}).json()] == ["wordpress-developer"]
    assert [a["key"] for a in ceo.get(BASE, params={"q": "wordpress"}).json()] == ["wordpress-developer"]
    assert ceo.get(BASE, params={"status": "active"}).json() == []
    d = ceo.get(f"{BASE}/sales-manager").json()
    assert d["department"]["key"] == "sales" and d["status"] == "draft" and d["model_configured"] is False
    assert d["role_instructions"].startswith("# Role: Sales Manager") and SHARED_MARKER not in d["role_instructions"]
    assert d["shared_rules"].startswith(SHARED_MARKER) and len(d["responsibilities"]) == 7
    assert ceo.get(f"{BASE}/nobody").status_code == 404


def test_catalog(ceo):
    c = ceo.get(f"{BASE}/catalog").json()
    ext = {p["key"] for p in c["permissions"] if p["requires_approval"]}
    assert {"email.send", "client.contact", "social.publish", "proposal.send", "payment.make", "website.modify", "data.delete"} == ext
    assert {t["key"] for t in c["tools"]} == {"tasks.overview", "projects.overview", "leads.overview", "approvals.overview",
                                               "clients.overview", "activity.recent", "project.detail", "team.workload",
                                               "leads.pipeline", "lead.detail", "website.check", "site.audit", "services.catalog"}
    assert all(t["group"] == "read" for t in c["tools"]) and c["activation_requires_model"] is True


def test_permissions(url):
    v = client(url, VIEWER)
    assert v.get(BASE).status_code == 200
    assert v.patch(f"{BASE}/sales-manager", json={"name": "X"}, headers=ORIGIN).status_code == 403
    assert v.post(BASE, json={"name": "X", "job_title": "Y", "department_key": "sales"}, headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/sales-manager", headers=ORIGIN).status_code == 403
    assert client(url).get(BASE).status_code == 401


# ---------- create ----------

def test_create_agent(ceo, db):
    body = {
        "name": "Mona", "name_ar": "منى", "job_title": "SEO Specialist", "job_title_ar": "أخصائية سيو",
        "department_key": "marketing", "description": "Search visibility",
        "responsibilities": [" Keyword research ", "Keyword research", "", "Technical SEO audits"],
        "role_instructions": "# Role: SEO Specialist\n\nImprove organic search.",
        "permissions": ["drafts.create", "company.read", "drafts.create"],
    }
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["key"] == "seo-specialist" and a["avatar_initials"] == "SS" and a["status"] == "draft"
    assert a["responsibilities"] == ["Keyword research", "Technical SEO audits"]
    assert a["permissions"] == ["company.read", "drafts.create"]  # catalog order, no duplicates
    assert a["role_instructions"] == "# Role: SEO Specialist\n\nImprove organic search."
    stored = db.scalar(select(Agent.system_instructions).where(Agent.key == "seo-specialist"))
    assert SHARED_MARKER in stored and "CEO approval is required" in stored  # shared rules always appended
    assert last(db, "agent.created").details["department"] == "marketing"
    # same title again -> numbered key
    r2 = ceo.post(BASE, json={"name": "Second", "job_title": "SEO Specialist", "department_key": "marketing"}, headers=ORIGIN)
    assert r2.json()["key"] == "seo-specialist-2"
    assert ceo.delete(f"{BASE}/seo-specialist-2", headers=ORIGIN).status_code == 204


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"name": "", "job_title": "T", "department_key": "sales"}, 422, None),
        ({"name": "N", "job_title": "T", "department_key": "nope"}, 422, "invalid_department"),
        ({"name": "N", "job_title": "T", "department_key": "sales", "permissions": ["root.all"]}, 422, "unknown_permission"),
        ({"name": "N", "job_title": "T", "department_key": "sales", "avatar_initials": "a-b"}, 422, "invalid_initials"),
        ({"name": "N", "job_title": "T", "department_key": "sales", "key": "Bad Key"}, 422, "invalid_key"),
        ({"name": "N", "job_title": "T", "department_key": "sales", "key": "sales-manager"}, 409, "key_taken"),
        ({"name": "N", "job_title": "T", "department_key": "sales", "responsibilities": ["x" * 201]}, 422, "too_long"),
        ({"name": "N", "job_title": "T", "department_key": "sales", "responsibilities": [f"r{i}" for i in range(21)]}, 422, "too_many"),
    ],
)
def test_create_validation(ceo, body, status, code):
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


def test_cannot_create_in_inactive_department(ceo, db):
    db.execute(update(Department).where(Department.key == "support").values(is_active=False))
    db.commit()
    try:
        r = ceo.post(BASE, json={"name": "N", "job_title": "T", "department_key": "support"}, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "department_inactive"
    finally:
        db.execute(update(Department).where(Department.key == "support").values(is_active=True))
        db.commit()


# ---------- update ----------

def test_update_profile_instructions_permissions(ceo, db):
    r = ceo.patch(
        f"{BASE}/project-manager",
        json={"job_title_ar": "مدير مشروعات", "role_instructions": "# Role: Project Manager\n\nPlan in two-week sprints.",
              "permissions": ["company.read", "email.send"], "responsibilities": ["Plan sprints"]},
        headers=ORIGIN,
    )
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["job_title_ar"] == "مدير مشروعات" and a["permissions"] == ["company.read", "email.send"]
    assert a["role_instructions"].endswith("two-week sprints.") and a["responsibilities"] == ["Plan sprints"]
    stored = db.scalar(select(Agent.system_instructions).where(Agent.key == "project-manager"))
    assert stored.count(SHARED_MARKER) == 1
    e = last(db, "agent.updated")
    assert set(e.details["changes"]) == {"job_title_ar", "role_instructions", "permissions", "responsibilities"}


def test_shared_rules_cannot_be_removed_or_duplicated(ceo, db):
    shared = ceo.get(f"{BASE}/wordpress-developer").json()["shared_rules"]
    # sending the full text (role + shared) must not duplicate the rules
    ceo.patch(f"{BASE}/wordpress-developer", json={"role_instructions": "# Role: WP\n\n" + shared}, headers=ORIGIN)
    stored = db.scalar(select(Agent.system_instructions).where(Agent.key == "wordpress-developer"))
    assert stored.count(SHARED_MARKER) == 1
    # empty role text still keeps the shared rules
    ceo.patch(f"{BASE}/wordpress-developer", json={"role_instructions": ""}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(Agent.system_instructions).where(Agent.key == "wordpress-developer")).startswith(SHARED_MARKER)


def test_status_rules(ceo, db):
    r = ceo.patch(f"{BASE}/sales-researcher", json={"status": "active"}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "model_not_configured"
    assert ceo.patch(f"{BASE}/sales-researcher", json={"status": "paused"}, headers=ORIGIN).json()["status"] == "paused"
    assert last(db, "agent.status_changed").details["changes"]["status"] == ["draft", "paused"]
    assert ceo.patch(f"{BASE}/sales-researcher", json={"status": "draft"}, headers=ORIGIN).json()["status"] == "draft"
    assert ceo.patch(f"{BASE}/sales-researcher", json={"status": "working"}, headers=ORIGIN).status_code == 422
    assert ceo.patch(f"{BASE}/sales-researcher", json={"tools": ["browser"]}, headers=ORIGIN).json()["detail"]["code"] == "unknown_tool"


def test_activation_needs_a_company_ai_provider(url, db):
    """Phase 7: an AI employee can be activated once the company has an AI provider; its own model is optional."""
    c = TestClient(create_app(Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_api_key="freellmapi-x")))
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 200
    r = c.patch(f"{BASE}/project-manager", json={"status": "active", "model_name": " groq/llama-3.3-70b ", "memory_enabled": True,
                                                 "memory_recent_reports": 2}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "active" and body["model_name"] == "groq/llama-3.3-70b" and body["model_provider"] == "freellmapi"
    assert body["memory_config"] == {"enabled": True, "recent_reports": 2} and body["model_configured"] is True
    changes = last(db, "agent.updated").details["changes"]
    assert changes["model_name"] == [None, "groq/llama-3.3-70b"] and changes["status"] == ["draft", "active"]
    r = c.patch(f"{BASE}/project-manager", json={"model_name": "", "status": "draft"}, headers=ORIGIN).json()
    assert r["model_name"] is None and r["model_provider"] is None


def test_move_department_clears_head(ceo, db):
    head = str(db.scalar(select(Agent.id).where(Agent.key == "sales-manager")))
    assert ceo.patch("/api/v1/departments/sales", json={"head_agent_id": head}, headers=ORIGIN).status_code == 200
    assert ceo.get(f"{BASE}/sales-manager").json()["is_department_head"] is True
    r = ceo.patch(f"{BASE}/sales-manager", json={"department_key": "marketing"}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["department"]["key"] == "marketing" and r.json()["is_department_head"] is False
    assert ceo.get("/api/v1/departments/sales").json()["head_agent"] is None
    e = last(db, "agent.moved")
    assert e.details["changes"]["department"] == ["sales", "marketing"] and e.details["head_of_old_department_cleared"] == "sales"
    ceo.patch(f"{BASE}/sales-manager", json={"department_key": "sales"}, headers=ORIGIN)


def test_update_validation(ceo):
    assert ceo.patch(f"{BASE}/sales-manager", json={"name": None}, headers=ORIGIN).status_code == 422
    assert ceo.patch(f"{BASE}/sales-manager", json={"department_key": "nope"}, headers=ORIGIN).json()["detail"]["code"] == "invalid_department"
    assert ceo.patch(f"{BASE}/sales-manager", json={"permissions": ["x.y"]}, headers=ORIGIN).json()["detail"]["code"] == "unknown_permission"
    assert ceo.patch(f"{BASE}/missing", json={"name": "X"}, headers=ORIGIN).status_code == 404


def test_no_change_no_audit(ceo, db):
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1))
    name = ceo.get(f"{BASE}/sales-manager").json()["name"]
    ceo.patch(f"{BASE}/sales-manager", json={"name": name}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1)) == before


# ---------- delete ----------

def test_delete_rules(ceo, db):
    ceo.patch(f"{BASE}/seo-specialist", json={"status": "paused"}, headers=ORIGIN)
    r = ceo.delete(f"{BASE}/seo-specialist", headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "agent_in_use"
    ceo.patch(f"{BASE}/seo-specialist", json={"status": "disabled"}, headers=ORIGIN)
    assert ceo.delete(f"{BASE}/seo-specialist", headers=ORIGIN).status_code == 204
    assert ceo.get(f"{BASE}/seo-specialist").status_code == 404
    assert last(db, "agent.deleted").details["name_ar"] == "منى"


def test_deleting_department_head_clears_reference(ceo, db):
    r = ceo.post(BASE, json={"name": "Temp", "job_title": "Temp Lead", "department_key": "marketing"}, headers=ORIGIN).json()
    assert ceo.patch("/api/v1/departments/marketing", json={"head_agent_id": r["id"]}, headers=ORIGIN).status_code == 200
    assert ceo.delete(f"{BASE}/{r['key']}", headers=ORIGIN).status_code == 204
    assert ceo.get("/api/v1/departments/marketing").json()["head_agent"] is None


def test_dashboard_reflects_new_agent(ceo):
    before = ceo.get("/api/v1/dashboard/summary").json()["agents"]["total"]
    r = ceo.post(BASE, json={"name": "Count", "job_title": "Counter", "department_key": "support"}, headers=ORIGIN).json()
    assert ceo.get("/api/v1/dashboard/summary").json()["agents"]["total"] == before + 1
    ceo.delete(f"{BASE}/{r['key']}", headers=ORIGIN)
