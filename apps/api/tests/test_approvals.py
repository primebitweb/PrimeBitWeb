"""Phase 5.7: approvals, emergency stop and the execution guard.

The guard (consume_approval) is what AI tools will call before any external action from Phase 7,
so its refusals are tested one by one, including two workers racing for the same approval.
"""

import threading
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.approvals import ApprovalError, consume_approval, create_request, now_utc, payload_hash
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, ApprovalRequest, AuditLog, SystemControl, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
PARTNER = ("partner@primebitweb.com", "Orange-River-Lamp-31")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/approvals"
STOP = "/api/v1/system/emergency-stop"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_approvals") as u:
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


EMAIL = {"action": "email.send", "title": "Send the quotation email", "target": "hany@deltaclinics.com", "content": "Dear Dr. Hany, please find our offer…"}


def ask(c, **kw):
    r = c.post(BASE, json={**EMAIL, **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def last(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


def set_stop(db, on: bool):
    db.execute(update(SystemControl).where(SystemControl.id == 1).values(emergency_stop=on, emergency_reason="test" if on else None))
    db.commit()


# ---------- requesting ----------

def test_request_records_exact_payload_hash_and_risk(ceo, db):
    r = ask(ceo, title="  Send   the quotation email ")
    assert r["code"] == "APR-0001" and r["status"] == "pending" and r["risk"] == "medium" and r["title"] == "Send the quotation email"
    assert r["payload"] == {"target": "hany@deltaclinics.com", "content": "Dear Dr. Hany, please find our offer…"}
    assert r["payload_hash"] == payload_hash({"content": r["payload"]["content"], "target": r["payload"]["target"]})  # key order does not matter
    assert r["requested_by_user"]["email"] == CEO[0] and r["requested_by_agent"] is None
    e = last(db, "approval.requested")
    assert e.details["payload_hash"] == r["payload_hash"] and e.details["risk"] == "medium"
    pay = ask(ceo, action="payment.make", title="Pay hosting", target="Hosting company", content="Annual plan", amount="1500.5", currency="USD")
    assert pay["risk"] == "high" and pay["payload"]["amount"] == "1500.50" and pay["payload"]["currency"] == "USD"


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"action": "drafts.create"}, 422, None),  # not an approval action
        ({"title": "   "}, 422, None),
        ({"content": ""}, 422, None),
        ({"action": "payment.make"}, 422, "amount_required"),
        ({"action": "payment.make", "amount": "10"}, 422, "amount_required"),
        ({"amount": "10", "currency": "EGP"}, 422, "amount_not_allowed"),
        ({"action": "payment.make", "amount": "-5", "currency": "EGP"}, 422, None),
        ({"expires_in_hours": 0}, 422, None),
        ({"expires_in_hours": 721}, 422, None),
        ({"related_type": "client"}, 422, "invalid_related"),
        ({"related_type": "client", "related_id": "00000000-0000-0000-0000-000000000000"}, 422, "invalid_related"),
        ({"content": "x" * 10001}, 422, None),
    ],
)
def test_request_validation(ceo, body, status, code):
    r = ceo.post(BASE, json={**EMAIL, **body}, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


def test_related_record_is_shown(ceo):
    c = ceo.post("/api/v1/clients", json={"name": "Related Client Co"}, headers=ORIGIN).json()
    r = ask(ceo, related_type="client", related_id=c["id"])
    assert r["related"] == {"type": "client", "id": c["id"], "name": "Related Client Co"}


# ---------- deciding ----------

def test_approve_reject_cancel_and_conflicts(ceo, partner, db):
    a = ask(partner)  # the second founder asks, the CEO decides
    ok = ceo.post(f"{BASE}/{a['id']}/approve", json={"note": "Go ahead"}, headers=ORIGIN).json()
    assert ok["status"] == "approved" and ok["decided_by"]["email"] == CEO[0] and ok["decision_note"] == "Go ahead"
    assert last(db, "approval.approved").details["self_approved"] is False
    again = ceo.post(f"{BASE}/{a['id']}/reject", json={"note": "no"}, headers=ORIGIN)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "approval_approved"

    b = ask(partner)
    r = ceo.post(f"{BASE}/{b['id']}/reject", json={"note": "  "}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_required"
    rej = ceo.post(f"{BASE}/{b['id']}/reject", json={"note": "Wrong price"}, headers=ORIGIN).json()
    assert rej["status"] == "rejected" and last(db, "approval.rejected").details["note"] == "Wrong price"

    c = ask(ceo)
    mine = ceo.post(f"{BASE}/{c['id']}/approve", json={}, headers=ORIGIN).json()
    assert mine["status"] == "approved" and last(db, "approval.approved").details["self_approved"] is True

    d = ask(partner)
    assert partner.post(f"{BASE}/{d['id']}/cancel", json={"note": "Not needed"}, headers=ORIGIN).json()["status"] == "cancelled"
    assert ceo.post(f"{BASE}/{d['id']}/approve", json={}, headers=ORIGIN).json()["detail"]["code"] == "approval_cancelled"
    # an approved but unused request can still be withdrawn
    assert ceo.post(f"{BASE}/{c['id']}/cancel", json={}, headers=ORIGIN).json()["status"] == "cancelled"


def test_expiry(ceo, db):
    a = ask(ceo, expires_in_hours=1)
    db.execute(update(ApprovalRequest).where(ApprovalRequest.id == uuid.UUID(a["id"])).values(expires_at=now_utc() - timedelta(minutes=1)))
    db.commit()
    got = ceo.get(f"{BASE}/{a['id']}").json()
    assert got["status"] == "expired"
    e = last(db, "approval.expired")
    assert e.actor_type == "system" and e.details["code"] == a["code"]
    r = ceo.post(f"{BASE}/{a['id']}/approve", json={}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "approval_expired"


def test_list_filters_and_summary(ceo, partner):
    names = lambda **p: [x["code"] for x in ceo.get(BASE, params={"limit": 200, **p}).json()["items"]]  # noqa: E731
    pending = names(status="pending")
    assert pending and all(x["status"] == "pending" for x in ceo.get(BASE, params={"status": "pending", "limit": 200}).json()["items"])
    assert set(names(status="approved,rejected")) >= {ceo.get(BASE, params={"status": "rejected"}).json()["items"][0]["code"]}
    assert all(x["action"] == "payment.make" for x in ceo.get(BASE, params={"action": "payment.make"}).json()["items"])
    assert all(x["requested_by_user"]["email"] == PARTNER[0] for x in partner.get(BASE, params={"mine": True, "limit": 200}).json()["items"])
    assert names(q="APR-0001") == ["APR-0001"]
    first = ceo.get(BASE, params={"limit": 200}).json()["items"]
    assert first[0]["status"] == "pending"  # pending first by default
    s = ceo.get(f"{BASE}/summary").json()
    assert s["pending"] == len(pending) and s["high_risk"] >= 1 and s["emergency_stop"]["active"] is False
    assert ceo.get(BASE, params={"status": "done"}).json()["detail"]["code"] == "invalid_status"
    cat = ceo.get(f"{BASE}/catalog").json()
    assert {a["key"] for a in cat["actions"]} == {"email.send", "client.contact", "social.publish", "proposal.send", "payment.make", "website.modify", "data.delete", "team.announce"}
    # only a workflow may ask for team.announce (Phase 8); people pick from the rest
    assert {a["key"] for a in cat["actions"] if a.get("workflow_only")} == {"team.announce"}


# ---------- emergency stop ----------

def test_emergency_stop(url, ceo, db):
    viewer = client(url, VIEWER)
    assert viewer.get(STOP).json()["active"] is False
    assert viewer.post(STOP, json={"active": True, "reason": "x"}, headers=ORIGIN).status_code == 403
    r = ceo.post(STOP, json={"active": True, "reason": "  "}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_required"
    on = ceo.post(STOP, json={"active": True, "reason": "Suspicious email drafts"}, headers=ORIGIN).json()
    assert on["active"] is True and on["reason"] == "Suspicious email drafts" and viewer.get(STOP).json()["active"] is True
    assert last(db, "system.emergency_stop_on").details["reason"] == "Suspicious email drafts"
    a = ask(ceo)  # asking is still possible (it queues), approving is not
    r = ceo.post(f"{BASE}/{a['id']}/approve", json={}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "emergency_stop_active"
    assert ceo.post(f"{BASE}/{a['id']}/reject", json={"note": "Stopped"}, headers=ORIGIN).status_code == 200  # rejecting is allowed
    assert ceo.get(f"{BASE}/summary").json()["emergency_stop"]["active"] is True
    off = ceo.post(STOP, json={"active": False}, headers=ORIGIN).json()
    assert off["active"] is False and off["reason"] is None
    assert ceo.post(STOP, json={"active": False}, headers=ORIGIN).status_code == 200  # already off: no-op


# ---------- the execution guard ----------

def approved_request(db, ceo_user, action="email.send", payload=None, hours=72):
    payload = payload or {"target": "a@b.com", "content": "Hello"}
    r = create_request(db, action=action, title="Guard test", payload=payload, requested_by_user=ceo_user, expires_in_hours=hours)
    r.status, r.decided_at, r.decided_by_user_id = "approved", now_utc(), ceo_user.id
    db.commit()
    return r, payload


def test_guard_allows_exactly_once_and_only_the_approved_payload(db):
    me = db.scalar(select(User).where(User.email == CEO[0]))
    r, payload = approved_request(db, me)
    with pytest.raises(ApprovalError) as e:
        consume_approval(db, r.id, action="email.send", payload={**payload, "content": "Hello!!"}, executor="test-tool")
    assert e.value.code == "approval_payload_mismatch"
    with pytest.raises(ApprovalError) as e:
        consume_approval(db, r.id, action="client.contact", payload=payload, executor="test-tool")
    assert e.value.code == "approval_action_mismatch"
    used = consume_approval(db, r.id, action="email.send", payload=dict(reversed(list(payload.items()))), executor="test-tool")
    db.commit()
    assert used.status == "executed" and used.executed_at is not None
    with pytest.raises(ApprovalError) as e:
        consume_approval(db, r.id, action="email.send", payload=payload, executor="test-tool")
    assert e.value.code == "approval_used"
    blocked = list(db.scalars(select(AuditLog).where(AuditLog.action == "approval.execution_blocked", AuditLog.entity_id == r.id)))
    assert {b.details["reason"] for b in blocked} == {"approval_payload_mismatch", "approval_action_mismatch", "approval_used"}
    assert last(db, "approval.executed").actor_label == "test-tool"


def test_guard_refuses_pending_rejected_expired_and_during_emergency(db):
    me = db.scalar(select(User).where(User.email == CEO[0]))
    pending = create_request(db, action="email.send", title="Pending", payload={"t": 1}, requested_by_user=me)
    db.commit()
    with pytest.raises(ApprovalError) as e:
        consume_approval(db, pending.id, action="email.send", payload={"t": 1}, executor="t")
    assert e.value.code == "approval_not_approved"
    old, payload = approved_request(db, me)
    db.execute(update(ApprovalRequest).where(ApprovalRequest.id == old.id).values(expires_at=now_utc() - timedelta(seconds=1)))
    db.commit()
    with pytest.raises(ApprovalError) as e:
        consume_approval(db, old.id, action="email.send", payload=payload, executor="t")
    assert e.value.code == "approval_expired"
    fresh, payload = approved_request(db, me)
    set_stop(db, True)
    try:
        with pytest.raises(ApprovalError) as e:
            consume_approval(db, fresh.id, action="email.send", payload=payload, executor="t")
        assert e.value.code == "emergency_stop_active"
    finally:
        set_stop(db, False)
    assert consume_approval(db, fresh.id, action="email.send", payload=payload, executor="t").status == "executed"
    db.commit()
    with pytest.raises(ApprovalError) as e:
        consume_approval(db, uuid.uuid4(), action="email.send", payload={}, executor="t")
    assert e.value.code == "approval_not_found"


def test_guard_two_workers_race_for_one_approval(url, db):
    me = db.scalar(select(User).where(User.email == CEO[0]))
    r, payload = approved_request(db, me)
    results: list[str] = []
    barrier = threading.Barrier(2)

    def worker():
        eng = create_engine(url)
        with Session(eng) as s:
            barrier.wait()
            try:
                consume_approval(s, r.id, action="email.send", payload=payload, executor="worker")
                s.commit()
                results.append("ran")
            except ApprovalError as e:
                results.append(e.code)
        eng.dispose()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["approval_used", "ran"]


# ---------- AI employees as requesters ----------

def test_agent_requests_follow_agent_permissions(ceo, db):
    agent = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    with pytest.raises(ApprovalError) as e:
        create_request(db, action="email.send", title="Agent email", payload={"to": "x@y.com"}, requested_by_agent=agent)
    assert e.value.code == "agent_not_permitted"
    db.rollback()
    ceo.patch("/api/v1/agents/sales-manager", json={"permissions": ["email.send"]}, headers=ORIGIN)
    db.expire_all()
    agent = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    r = create_request(db, action="email.send", title="Agent email", payload={"to": "x@y.com"}, requested_by_agent=agent)
    db.commit()
    got = ceo.get(f"{BASE}/{r.id}").json()
    assert got["requested_by_agent"]["key"] == "sales-manager" and got["requested_by_user"] is None
    assert last(db, "approval.requested").actor_type == "agent"
    with pytest.raises(ApprovalError) as e:
        create_request(db, action="email.send", title="Two requesters", payload={}, requested_by_agent=agent,
                       requested_by_user=db.scalar(select(User).where(User.email == CEO[0])))
    assert e.value.code == "requester_required"
    db.rollback()
    # deleting the AI employee cancels what it was still waiting for
    ceo.patch("/api/v1/agents/sales-manager", json={"status": "disabled"}, headers=ORIGIN)
    assert ceo.delete("/api/v1/agents/sales-manager", headers=ORIGIN).status_code == 204
    after = ceo.get(f"{BASE}/{r.id}").json()
    assert after["status"] == "cancelled" and after["requested_by_agent"] is None


# ---------- permissions / dashboard ----------

def test_permissions(url, ceo, partner):
    a = ask(partner)
    v = client(url, VIEWER)
    assert v.get(BASE).status_code == 200 and v.get(f"{BASE}/{a['id']}").status_code == 200
    assert v.post(BASE, json=EMAIL, headers=ORIGIN).status_code == 403
    assert v.post(f"{BASE}/{a['id']}/approve", json={}, headers=ORIGIN).status_code == 403
    assert v.post(f"{BASE}/{a['id']}/reject", json={"note": "x"}, headers=ORIGIN).status_code == 403
    assert v.post(f"{BASE}/{a['id']}/cancel", json={}, headers=ORIGIN).status_code == 403
    assert client(url).get(BASE).status_code == 401 and client(url).get(STOP).status_code == 401
    other = TestClient(create_app(Settings(app_env="test", database_url=url)))
    other.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN)
    assert other.post(f"{BASE}/{a['id']}/approve", json={}, headers={"Origin": "https://evil.example"}).status_code == 403  # CSRF
    assert ceo.get(f"{BASE}/not-a-uuid").status_code == 404


def test_dashboard_block(url, ceo):
    d = ceo.get("/api/v1/dashboard/summary").json()["approvals"]
    s = ceo.get(f"{BASE}/summary").json()
    assert d["pending"] == s["pending"] and d["high_risk"] == s["high_risk"] and len(d["next"]) == len(s["next"])
    assert client(url, VIEWER).get("/api/v1/dashboard/summary").json()["approvals"]["pending"] == s["pending"]
