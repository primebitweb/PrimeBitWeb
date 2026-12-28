"""Phase 5.8: in-app notifications.

Who gets told about what (never yourself, only people allowed to open it), reminders that appear
once (overdue / due today / follow-up / approval expiring), and that people only ever see and
change their own notifications.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.approvals import create_request
from app.core.config import Settings
from app.core.notify import company_today
from app.main import create_app
from app.models import Agent, ApprovalRequest, Notification, Task, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
PARTNER = ("partner@primebitweb.com", "Orange-River-Lamp-31")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
N = "/api/v1/notifications"
EMAIL = {"action": "email.send", "title": "Send the quotation email", "target": "hany@deltaclinics.com", "content": "Dear Dr. Hany…"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_notifications") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, PARTNER[0], "Second Founder", PARTNER[1], ["ceo"])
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
def partner(url):
    return client(url, PARTNER)


@pytest.fixture(scope="module")
def viewer(url):
    return client(url, VIEWER)


@pytest.fixture(autouse=True)
def clean(db):
    """Each test starts with no notifications, tasks, leads or approvals and the stop off."""
    db.execute(delete(Notification))
    db.execute(delete(Task))
    db.execute(delete(ApprovalRequest))
    db.execute(update(Agent).values(permissions=[]))
    from app.models import Lead, SystemControl
    db.execute(delete(Lead))
    db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None))
    db.commit()


def uid(db, who):
    return db.scalar(select(User.id).where(User.email == who[0]))


def mine(c, **params):
    r = c.get(N, params={"limit": 100, **params})
    assert r.status_code == 200, r.text
    return r.json()


def types(c, **params):
    return [n["type"] for n in mine(c, **params)["items"]]


def ask(c, **kw):
    r = c.post("/api/v1/approvals", json={**EMAIL, **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def new_task(c, **kw):
    r = c.post("/api/v1/tasks", json={"title": "Fix checkout on Tamr store", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- approvals ----------

def test_request_tells_deciders_but_not_the_requester(ceo, partner, viewer):
    a = ask(ceo)
    p = mine(partner)["items"]
    assert [n["type"] for n in p] == ["approval.requested"]
    n = p[0]
    assert n["params"]["code"] == a["code"] and n["params"]["by"] == "Test CEO" and n["params"]["action"] == "email.send"
    assert n["link"] == f"/approvals/{a['id']}" and n["entity_type"] == "approval" and n["category"] == "approvals"
    assert n["severity"] == "info" and n["read_at"] is None
    assert types(ceo) == []          # not told about your own request
    assert types(viewer) == []       # viewer can't decide


def test_high_risk_request_is_a_warning(ceo, partner):
    ask(ceo, action="website.modify", title="Update WooCommerce on Tamr")
    assert mine(partner)["items"][0]["severity"] == "warning"


def test_decisions_tell_the_requester(ceo, partner):
    a = ask(ceo)
    assert partner.post(f"/api/v1/approvals/{a['id']}/approve", json={"note": "Go ahead"}, headers=ORIGIN).status_code == 200
    n = mine(ceo)["items"]
    assert [x["type"] for x in n] == ["approval.approved"]
    assert n[0]["params"]["by"] == "Second Founder" and n[0]["params"]["note"] == "Go ahead" and n[0]["severity"] == "success"

    b = ask(ceo, title="Second offer")
    assert partner.post(f"/api/v1/approvals/{b['id']}/reject", json={"note": "Price too low"}, headers=ORIGIN).status_code == 200
    assert mine(ceo)["items"][0]["type"] == "approval.rejected"

    c = ask(ceo, title="Third offer")
    assert partner.post(f"/api/v1/approvals/{c['id']}/cancel", json={}, headers=ORIGIN).status_code == 200
    assert mine(ceo)["items"][0]["type"] == "approval.cancelled"


def test_deciding_or_withdrawing_your_own_request_tells_nobody_else(ceo, partner):
    a = ask(ceo)
    ceo.post(f"/api/v1/approvals/{a['id']}/approve", json={}, headers=ORIGIN)
    b = ask(ceo, title="Withdraw me")
    ceo.post(f"/api/v1/approvals/{b['id']}/cancel", json={}, headers=ORIGIN)
    assert types(ceo) == []
    assert types(partner) == ["approval.requested", "approval.requested"]


def test_expired_request_tells_the_requester_once(ceo, db):
    a = ask(ceo)
    db.execute(update(ApprovalRequest).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    db.commit()
    assert types(ceo) == ["approval.expired"]
    assert types(ceo) == ["approval.expired"]   # running reminders again adds nothing
    assert mine(ceo)["items"][0]["params"]["code"] == a["code"]


def test_expiring_soon_reminds_deciders_once(ceo, partner):
    a = ask(ceo, expires_in_hours=5)
    got = types(partner)
    assert got.count("approval.expiring") == 1 and got.count("approval.requested") == 1
    assert types(partner).count("approval.expiring") == 1
    exp = next(n for n in mine(partner)["items"] if n["type"] == "approval.expiring")
    assert exp["params"]["code"] == a["code"] and exp["severity"] == "warning"


def test_agent_request_names_the_ai_employee(ceo, partner, db):
    ceo.patch("/api/v1/agents/sales-manager", json={"permissions": ["email.send"]}, headers=ORIGIN)
    agent = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    create_request(db, action="email.send", title="Agent email", payload={"to": "x@y.com"}, requested_by_agent=agent)
    db.commit()
    for c in (ceo, partner):      # nobody asked in person, so every decider is told
        n = mine(c)["items"][0]
        assert n["type"] == "approval.requested" and n["params"]["by"] == agent.name and n["params"]["by_agent"] is True


def test_emergency_stop_tells_everyone_else(ceo, partner, viewer):
    assert ceo.post("/api/v1/system/emergency-stop", json={"active": True, "reason": "Checking agent permissions"}, headers=ORIGIN).status_code == 200
    for c in (partner, viewer):
        n = mine(c)["items"][0]
        assert n["type"] == "system.emergency_stop_on" and n["params"]["reason"] == "Checking agent permissions" and n["severity"] == "error"
    assert types(ceo) == []
    ceo.post("/api/v1/system/emergency-stop", json={"active": False}, headers=ORIGIN)
    assert types(viewer) == ["system.emergency_stop_off", "system.emergency_stop_on"]


def test_turning_stop_off_keeps_previous_reason_in_audit(ceo, db):
    from app.models import AuditLog
    ceo.post("/api/v1/system/emergency-stop", json={"active": True, "reason": "Audit reason"}, headers=ORIGIN)
    ceo.post("/api/v1/system/emergency-stop", json={"active": False}, headers=ORIGIN)
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "system.emergency_stop_off").order_by(AuditLog.occurred_at.desc()))
    assert entry.details == {"previous_reason": "Audit reason"}


# ---------- tasks ----------

def test_assigning_a_task_tells_the_assignee(ceo, partner, viewer, db):
    t = new_task(ceo, assignee_user_id=str(uid(db, PARTNER)), due_date=(company_today() + timedelta(days=3)).isoformat())
    n = mine(partner)["items"]
    assert [x["type"] for x in n] == ["task.assigned"]
    assert n[0]["params"]["code"] == t["code"] and n[0]["params"]["by"] == "Test CEO" and n[0]["link"] == f"/tasks/{t['id']}"
    new_task(ceo, title="Mine", assignee_user_id=str(uid(db, CEO)))
    assert types(ceo) == []       # assigning yourself tells nobody
    ceo.patch(f"/api/v1/tasks/{t['id']}", json={"assignee_user_id": str(uid(db, VIEWER))}, headers=ORIGIN)
    assert types(viewer) == ["task.assigned"]
    ceo.patch(f"/api/v1/tasks/{t['id']}", json={"title": "Renamed"}, headers=ORIGIN)
    assert types(viewer) == ["task.assigned"]   # other edits don't notify


def test_completing_a_task_tells_its_creator(ceo, partner, db):
    t = new_task(ceo, assignee_user_id=str(uid(db, PARTNER)))
    assert partner.patch(f"/api/v1/tasks/{t['id']}", json={"status": "done"}, headers=ORIGIN).status_code == 200
    n = mine(ceo)["items"]
    assert [x["type"] for x in n] == ["task.completed"] and n[0]["params"]["by"] == "Second Founder"
    own = new_task(ceo, title="Own task")
    ceo.patch(f"/api/v1/tasks/{own['id']}", json={"status": "done"}, headers=ORIGIN)
    assert types(ceo) == ["task.completed"]


def test_overdue_and_due_today_reminders_appear_once(ceo, partner, db):
    me = str(uid(db, PARTNER))
    today = company_today()
    late = new_task(ceo, title="Late one", assignee_user_id=me, due_date=(today - timedelta(days=2)).isoformat())
    new_task(ceo, title="Today one", assignee_user_id=me, due_date=today.isoformat())
    new_task(ceo, title="Done one", assignee_user_id=me, due_date=(today - timedelta(days=1)).isoformat(), status="done")
    new_task(ceo, title="Later one", assignee_user_id=me, due_date=(today + timedelta(days=5)).isoformat())
    got = types(partner)
    assert got.count("task.overdue") == 1 and got.count("task.due_today") == 1
    assert types(partner) == got                       # no duplicates on the next run
    overdue = next(n for n in mine(partner)["items"] if n["type"] == "task.overdue")
    assert overdue["params"]["code"] == late["code"] and overdue["severity"] == "warning"
    # a new due date that is also past gives a new reminder
    ceo.patch(f"/api/v1/tasks/{late['id']}", json={"due_date": (today - timedelta(days=1)).isoformat()}, headers=ORIGIN)
    assert types(partner).count("task.overdue") == 2


# ---------- leads ----------

def test_lead_follow_up_due_reminds_the_owner(ceo, partner, db):
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    r = ceo.post("/api/v1/leads", json={"name": "Delta Clinics", "owner_user_id": str(uid(db, PARTNER)), "next_follow_up_at": past,
                                         "next_follow_up_note": "Call about the booking site"}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    lead = r.json()
    ceo.post("/api/v1/leads", json={"name": "Future Lead", "owner_user_id": str(uid(db, PARTNER)),
                                    "next_follow_up_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()}, headers=ORIGIN)
    n = [x for x in mine(partner)["items"] if x["type"] == "lead.follow_up_due"]
    assert len(n) == 1 and n[0]["params"]["name"] == "Delta Clinics" and n[0]["params"]["note"] == "Call about the booking site"
    assert n[0]["link"] == f"/leads/{lead['id']}"
    assert types(ceo) == []          # not the owner
    assert len([x for x in types(partner) if x == "lead.follow_up_due"]) == 1


def test_closed_lead_and_unowned_lead(ceo, partner, db):
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    won = ceo.post("/api/v1/leads", json={"name": "Won Lead", "owner_user_id": str(uid(db, PARTNER)), "next_follow_up_at": past}, headers=ORIGIN).json()
    assert ceo.patch(f"/api/v1/leads/{won['id']}", json={"stage": "lost", "lost_reason": "Budget"}, headers=ORIGIN).status_code == 200
    assert "lead.follow_up_due" not in types(partner)
    ceo.post("/api/v1/leads", json={"name": "Nobody's Lead", "next_follow_up_at": past}, headers=ORIGIN)
    assert types(ceo) == ["lead.follow_up_due"]   # no owner: the person who added it


# ---------- the API ----------

def test_filters_counts_and_marking(ceo, partner, db):
    ask(ceo)
    new_task(ceo, assignee_user_id=str(uid(db, PARTNER)))
    page = mine(partner)
    assert page["total"] == 2 and page["unread"] == 2
    assert page["unread_by_category"] == {"approvals": 1, "tasks": 1, "leads": 0, "workflows": 0, "system": 0}
    assert types(partner, category="tasks") == ["task.assigned"]
    first = page["items"][0]["id"]
    r = partner.post(f"{N}/{first}/read", headers=ORIGIN)
    assert r.status_code == 200 and r.json()["read_at"] is not None
    assert mine(partner, status="unread")["total"] == 1
    assert partner.post(f"{N}/{first}/unread", headers=ORIGIN).json()["read_at"] is None
    assert partner.post(f"{N}/read-all", params={"category": "approvals"}, headers=ORIGIN).status_code == 204
    assert mine(partner)["unread_by_category"]["approvals"] == 0 and mine(partner)["unread"] == 1
    partner.post(f"{N}/read-all", headers=ORIGIN)
    assert mine(partner)["unread"] == 0 and mine(partner)["total"] == 2
    bell = partner.get(f"{N}/unread").json()
    assert bell["unread"] == 0 and len(bell["latest"]) == 2


def test_paging(ceo, partner):
    for i in range(5):
        ask(ceo, title=f"Offer {i}")
    p1 = partner.get(N, params={"limit": 2}).json()
    p3 = partner.get(N, params={"limit": 2, "offset": 4}).json()
    assert p1["total"] == 5 and len(p1["items"]) == 2 and len(p3["items"]) == 1
    assert p1["items"][0]["params"]["title"] == "Offer 4"     # newest first


def test_only_your_own(ceo, partner, viewer):
    ask(ceo)
    other = mine(partner)["items"][0]["id"]
    assert ceo.post(f"{N}/{other}/read", headers=ORIGIN).status_code == 404
    assert viewer.post(f"{N}/{other}/unread", headers=ORIGIN).status_code == 404
    assert ceo.post(f"{N}/not-a-uuid/read", headers=ORIGIN).status_code == 404
    ceo.post(f"{N}/read-all", headers=ORIGIN)
    assert mine(partner)["unread"] == 1          # read-all only touches your own


def test_permissions_and_csrf(url, partner, viewer):
    assert client(url).get(N).status_code == 401
    assert viewer.get(N).status_code == 200 and viewer.get(f"{N}/unread").status_code == 200
    assert partner.post(f"{N}/read-all", headers={"Origin": "https://evil.example"}).status_code == 403  # CSRF
    assert partner.get(N, params={"category": "other"}).status_code == 422


def test_old_read_notifications_are_removed(ceo, partner, db):
    ask(ceo)
    ask(ceo, title="Keep me unread")
    ids = [n["id"] for n in mine(partner)["items"]]
    partner.post(f"{N}/{ids[0]}/read", headers=ORIGIN)
    old = datetime.now(timezone.utc) - timedelta(days=91)
    db.execute(update(Notification).values(created_at=old))
    db.execute(update(Notification).where(Notification.read_at.is_not(None)).values(read_at=old))
    db.commit()
    left = mine(partner)["items"]
    assert [n["id"] for n in left] == [ids[1]]     # the old unread one stays


def test_inactive_users_get_nothing(ceo, partner, db):
    db.execute(update(User).where(User.email == PARTNER[0]).values(is_active=False))
    db.commit()
    try:
        ask(ceo)
        db.expire_all()
        assert db.scalar(select(Notification).where(Notification.user_id == uid(db, PARTNER))) is None
    finally:
        db.execute(update(User).where(User.email == PARTNER[0]).values(is_active=True))
        db.commit()


def test_dashboard_count_includes_reminders(ceo, partner, db):
    new_task(ceo, title="Overdue for the dashboard", assignee_user_id=str(uid(db, PARTNER)),
             due_date=(company_today() - timedelta(days=1)).isoformat())
    d = partner.get("/api/v1/dashboard/summary").json()
    assert d["unread_notifications"] == 2      # assigned + overdue reminder
