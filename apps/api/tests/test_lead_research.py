"""Phase 11b.1: Lead Generation Center foundation — stages, priority, transparent score, findings with their basis,
duplicates (refuse + merge), do-not-contact list."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.core.leadkeys import domain_of
from app.main import create_app
from app.models import Agent, AuditLog, DoNotContact, Lead, LeadActivity, LeadFinding
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/leads"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_lead_research") as u:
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
        for m in (LeadFinding, LeadActivity, Lead, DoNotContact):
            s.execute(delete(m))
        s.commit()
        yield s
    eng.dispose()


def client(url, who=CEO):
    c = TestClient(create_app(Settings(app_env="test", database_url=url, workflow_worker=False)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(scope="module")
def ceo(url):
    return client(url)


def new(c, **kw):
    r = c.post(BASE, json={"name": "Lead", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def test_domain_keys():
    assert domain_of("https://www.Shop.Example.com/ar?x=1") == "shop.example.com"
    assert domain_of("shop.example.com") == "shop.example.com"
    assert domain_of("https://facebook.com/BrandOne/about") == "facebook.com/brandone"
    assert domain_of("https://brand.myshopify.com") == "brand.myshopify.com"
    assert domain_of("https://www.facebook.com/") is None and domain_of(None) is None


def test_new_stages_priority_and_lists(ceo, db):
    a = new(ceo, name="Researching Co", stage="researching", industry="Clinics", priority="high", next_action="Check their site speed")
    assert (a["stage"], a["priority"], a["industry"], a["next_action"]) == ("researching", "high", "Clinics", "Check their site speed")
    b = new(ceo, name="Talking Co", stage="negotiation", next_follow_up_at="2030-01-01T10:00:00+00:00")
    r = ceo.patch(f"{BASE}/{b['id']}", json={"stage": "not_relevant"}, headers=ORIGIN).json()
    assert r["stage"] == "not_relevant" and r["next_follow_up_at"] is None          # closed: no follow-up
    summary = ceo.get(f"{BASE}/summary").json()
    assert len(summary["stages"]) == 11 and summary["stages"]["researching"]["count"] == 1 and summary["open"] == 1
    assert [x["name"] for x in ceo.get(BASE, params={"stage": "open"}).json()["items"]] == ["Researching Co"]
    assert ceo.get(BASE, params={"priority": "high"}).json()["total"] == 1
    assert ceo.get(BASE, params={"industry": "clin"}).json()["total"] == 1
    assert ceo.get(BASE, params={"q": "clinics"}).json()["total"] == 1
    assert ceo.get(BASE, params={"stage": "maybe"}).json()["detail"]["code"] == "invalid_stage"
    assert ceo.post(BASE, json={"name": "X", "priority": "urgent"}, headers=ORIGIN).status_code == 422


def test_duplicates_refused_with_the_existing_lead(ceo, db):
    first = new(ceo, name="Nile Store", website="https://www.nilestore.example/ar", email="Info@NileStore.example", phone="+201001234567")
    for kw, key in ((dict(website="nilestore.example"), "domain"), (dict(email="info@nilestore.example"), "email"),
                    (dict(phone="01001234567", phone_country="EG"), "phone")):
        r = ceo.post(BASE, json={"name": "Nile Store 2", **kw}, headers=ORIGIN)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate_lead", kw
        assert r.json()["detail"]["leads"] == [{"id": first["id"], "name": "Nile Store", "stage": "new", "matched": [key]}]
    other = new(ceo, name="Other", website="https://facebook.com/other-brand")
    assert new(ceo, name="Another", website="https://facebook.com/another-brand")["id"]   # same shared host, other page
    r = ceo.patch(f"{BASE}/{other['id']}", json={"email": "INFO@nilestore.example"}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["leads"][0]["id"] == first["id"]
    assert ceo.get(f"{BASE}/{first['id']}").json()["domain"] == "nilestore.example"


def test_findings_need_a_basis_and_verified_needs_a_source(ceo, db):
    lead = new(ceo, name="Speedy Shop", website="speedy.example")
    path = f"{BASE}/{lead['id']}/findings"
    r = ceo.post(path, json={"area": "speed", "basis": "verified", "statement": "Home page is 6.2 MB"}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "source_required"
    ok = ceo.post(path, json={"area": "speed", "basis": "verified", "statement": "Home page is 6.2 MB", "source_url": "https://speedy.example/"},
                  headers=ORIGIN)
    assert ok.status_code == 201 and ok.json()["created_by"]["full_name"] == "Test CEO"
    guess = ceo.post(path, json={"area": "conversion", "basis": "ai_assessment", "statement": "Checkout looks long"}, headers=ORIGIN).json()
    ceo.post(path, json={"area": "contact", "basis": "missing", "statement": "No public phone number"}, headers=ORIGIN)
    assert ceo.post(path, json={"area": "magic", "basis": "verified", "statement": "x"}, headers=ORIGIN).status_code == 422
    items = ceo.get(path).json()
    assert {(i["area"], i["basis"]) for i in items} == {("speed", "verified"), ("conversion", "ai_assessment"), ("contact", "missing")}
    assert ceo.get(f"{BASE}/{lead['id']}").json()["findings_count"] == 3
    assert ceo.delete(f"{path}/{guess['id']}", headers=ORIGIN).status_code == 204
    assert ceo.get(f"{BASE}/{lead['id']}").json()["findings_count"] == 2
    v = client(ceo.app.state.settings.database_url, VIEWER)
    assert v.get(path).status_code == 200 and v.post(path, json={"area": "other", "basis": "estimate", "statement": "x"}, headers=ORIGIN).status_code == 403


def test_score_is_the_sum_of_its_reasons(ceo, db):
    a, b = new(ceo, name="Score A"), new(ceo, name="Score B")
    reasons = [{"factor": "WooCommerce store", "points": 30, "basis": "verified", "note": "Found /cart and /shop"},
               {"factor": "Slow mobile pages", "points": 25, "basis": "verified"},
               {"factor": "Likely budget", "points": 10, "basis": "estimate"}]
    r = ceo.put(f"{BASE}/{a['id']}/score", json={"reasons": reasons, "priority": "high"}, headers=ORIGIN).json()
    assert r["score"] == 65 and r["priority"] == "high" and r["scored_by"] == "Test CEO" and len(r["score_reasons"]) == 3
    bad = ceo.put(f"{BASE}/{b['id']}/score", json={"reasons": [{"factor": "x", "points": 80, "basis": "estimate"}] * 2}, headers=ORIGIN)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "score_out_of_range"
    ceo.put(f"{BASE}/{b['id']}/score", json={"reasons": [{"factor": "Small site", "points": 20, "basis": "ai_assessment"}]}, headers=ORIGIN)
    assert [x["name"] for x in ceo.get(BASE, params={"sort": "score"}).json()["items"]][:2] == ["Score A", "Score B"]
    assert ceo.get(BASE, params={"min_score": 50}).json()["total"] == 1
    cleared = ceo.put(f"{BASE}/{b['id']}/score", json={"reasons": []}, headers=ORIGIN).json()
    assert cleared["score"] is None and cleared["scored_at"] is None
    assert db.scalar(select(AuditLog.details).where(AuditLog.action == "lead.scored").order_by(AuditLog.occurred_at))["score"] == 65


def test_merge_moves_everything_into_one_lead(ceo, db):
    keep = new(ceo, name="Delta Clinic", website="delta.example")
    db.execute(delete(Lead).where(Lead.name == "Delta Copy"))
    other = Lead(name="Delta Copy", email="hi@delta.example", city="Mansoura", industry="Clinics", priority="high", notes="Met at an event")
    db.add(other)
    db.flush()
    db.add_all([LeadActivity(lead_id=other.id, kind="call", body="Called them"),
                LeadFinding(lead_id=other.id, area="business", basis="ai_assessment", statement="Two branches")])
    db.commit()
    other_id = other.id
    r = ceo.post(f"{BASE}/{keep['id']}/merge", json={"other_id": str(other_id)}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    m = r.json()
    assert (m["email"], m["city"], m["industry"], m["priority"], m["website"]) == ("hi@delta.example", "Mansoura", "Clinics", "high", "https://delta.example")
    assert m["findings_count"] == 1 and m["activities_count"] == 2   # the call + the merge note
    db.expunge_all()
    assert db.scalar(select(Lead.id).where(Lead.id == other_id)) is None
    assert db.scalar(select(AuditLog).where(AuditLog.action == "lead.merged")).details["activities_moved"] == 1
    assert ceo.post(f"{BASE}/{keep['id']}/merge", json={"other_id": keep["id"]}, headers=ORIGIN).json()["detail"]["code"] == "same_lead"


def test_do_not_contact(ceo, db):
    path = "/api/v1/do-not-contact"
    e = ceo.post(path, json={"kind": "email", "value": " Owner@Blocked.example ", "reason": "Asked us not to write"}, headers=ORIGIN)
    assert e.status_code == 201 and e.json()["value"] == "owner@blocked.example"
    assert ceo.post(path, json={"kind": "email", "value": "owner@blocked.example"}, headers=ORIGIN).json()["detail"]["code"] == "already_listed"
    assert ceo.post(path, json={"kind": "phone", "value": "0100 123 4568"}, headers=ORIGIN).json()["value"] == "+201001234568"
    assert ceo.post(path, json={"kind": "domain", "value": "https://www.blocked.example/x"}, headers=ORIGIN).json()["value"] == "blocked.example"
    assert ceo.post(path, json={"kind": "domain", "value": "nothing"}, headers=ORIGIN).status_code == 422
    lead = new(ceo, name="Blocked Co", email="owner@blocked.example")
    d = ceo.get(f"{BASE}/{lead['id']}").json()
    assert [(x["kind"], x["value"]) for x in d["do_not_contact"]] == [("email", "owner@blocked.example")]
    # Deleting a lead on request keeps its keys on the list, so it is not found again.
    gone = new(ceo, name="Remove Me", email="me@remove.example", website="remove.example")
    assert ceo.delete(f"{BASE}/{gone['id']}", params={"do_not_contact": "true", "reason": "Asked to be removed"}, headers=ORIGIN).status_code == 204
    listed = {(x["kind"], x["value"], x["reason"]) for x in ceo.get(path).json()}
    assert {("email", "me@remove.example", "Asked to be removed"), ("domain", "remove.example", "Asked to be removed")} <= listed
    assert ceo.get(path, params={"q": "remove"}).json()[0]["value"] in ("me@remove.example", "remove.example")
    v = client(ceo.app.state.settings.database_url, VIEWER)
    assert v.post(path, json={"kind": "email", "value": "a@b.example"}, headers=ORIGIN).status_code == 403
    assert ceo.delete(f"{path}/{e.json()['id']}", headers=ORIGIN).status_code == 204
    assert ceo.get(f"{BASE}/{lead['id']}").json()["do_not_contact"] == []


def test_assigned_ai_employee(ceo, db):
    omar = db.scalar(select(Agent).where(Agent.key.like("%research%")))
    if omar is None:
        pytest.skip("seeded AI employees not present")
    lead = new(ceo, name="With Omar", assigned_agent_id=str(omar.id), found_url="https://maps.example/place/1",
               found_at="2026-12-29T10:00:00+00:00")
    assert lead["assigned_agent"]["id"] == str(omar.id) and lead["found_url"] == "https://maps.example/place/1"
    assert ceo.post(BASE, json={"name": "Bad agent", "assigned_agent_id": "00000000-0000-0000-0000-000000000000"},
                    headers=ORIGIN).json()["detail"]["code"] == "invalid_agent"
