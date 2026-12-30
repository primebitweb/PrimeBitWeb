"""Phase 5.4: CRM leads — CRUD, stages, follow-ups, activities, pipeline, convert to client, permissions, audit."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Lead, LeadActivity, Role, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
SALES = ("sales@primebitweb.com", "Pipeline-Only-Passphrase-7")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/leads"
CAIRO = ZoneInfo("Africa/Cairo")


@pytest.fixture(scope="module")
def url():
    with temp_database("test_leads") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            # A role that may manage leads but not clients (to test conversion permissions).
            from app.models import Permission

            sales = Role(key="sales", name="Sales", description="Leads only")
            sales.permissions = list(db.scalars(select(Permission).where(Permission.key.in_(["leads.read", "leads.manage"]))))
            db.add(sales)
            db.flush()
            create_user(db, SALES[0], "Sales Person", SALES[1], ["sales"])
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


def last(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


def new(ceo, **kw):
    r = ceo.post(BASE, json={"name": "Lead", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def iso(dt: datetime) -> str:
    return dt.isoformat()


# ---------- create / read ----------

def test_create_full_lead(ceo, db):
    owner = str(db.scalar(select(User.id).where(User.email == CEO[0])))
    follow = datetime.now(timezone.utc) + timedelta(days=2)
    lead = new(
        ceo, name="  Delta   Clinics ", contact_name="Dr. Hany", email="Hany@DeltaClinics.com", phone="0100 765 4321", phone_country="EG",
        website="deltaclinics.com", city="Tanta", country="Egypt", service="Booking website", source="social_media",
        estimated_value="45000.50", currency="EGP", notes="Wants online booking", next_follow_up_at=iso(follow),
        next_follow_up_note="Send portfolio", owner_user_id=owner,
    )
    assert lead["name"] == "Delta Clinics" and lead["email"] == "hany@deltaclinics.com" and lead["phone"] == "+201007654321"
    assert lead["website"] == "https://deltaclinics.com" and lead["stage"] == "new" and lead["estimated_value"] == "45000.50"
    assert lead["owner"]["email"] == CEO[0] and lead["created_by"]["email"] == CEO[0] and lead["activities_count"] == 0
    assert last(db, "lead.created").details["service"] == "Booking website"
    assert ceo.get(f"{BASE}/{lead['id']}").json()["next_follow_up_note"] == "Send portfolio"


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"name": ""}, 422, None),
        ({"name": "X", "stage": "won"}, 422, "convert_to_win"),
        ({"name": "X", "stage": "lost"}, 422, "lost_reason_required"),
        ({"name": "X", "stage": "maybe"}, 422, None),
        ({"name": "X", "currency": "BTC"}, 422, None),
        ({"name": "X", "estimated_value": "-5"}, 422, None),
        ({"name": "X", "estimated_value": "10.555"}, 422, None),
        ({"name": "X", "estimated_value": "99999999999"}, 422, None),
        ({"name": "X", "phone": "12345"}, 422, "invalid_phone"),
        ({"name": "X", "website": "javascript:alert(1)"}, 422, "invalid_website"),
        ({"name": "X", "next_follow_up_at": "2027-01-01T10:00:00"}, 422, None),  # no time zone
        ({"name": "X", "owner_user_id": "00000000-0000-0000-0000-000000000001"}, 422, "invalid_owner"),
    ],
)
def test_create_validation(ceo, body, status, code):
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


def test_lost_lead_with_reason_and_no_follow_up(ceo):
    lead = new(ceo, name="Lost On Arrival", stage="lost", lost_reason="Budget too small",
               next_follow_up_at=iso(datetime.now(timezone.utc) + timedelta(days=1)))
    assert lead["stage"] == "lost" and lead["lost_reason"] == "Budget too small" and lead["next_follow_up_at"] is None


# ---------- stages / follow-ups ----------

def test_stage_flow_and_audit(ceo, db):
    lead = new(ceo, name="Stage Flow", next_follow_up_at=iso(datetime.now(timezone.utc) + timedelta(hours=3)))
    lid = lead["id"]
    for stage in ("contacted", "qualified", "proposal"):
        assert ceo.patch(f"{BASE}/{lid}", json={"stage": stage}, headers=ORIGIN).json()["stage"] == stage
    assert last(db, "lead.stage_changed").details["changes"]["stage"] == ["qualified", "proposal"]
    r = ceo.patch(f"{BASE}/{lid}", json={"stage": "lost"}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "lost_reason_required"
    r = ceo.patch(f"{BASE}/{lid}", json={"stage": "lost", "lost_reason": "Chose a cheaper agency"}, headers=ORIGIN).json()
    assert r["stage"] == "lost" and r["next_follow_up_at"] is None  # closed leads need no follow-up
    e = last(db, "lead.stage_changed")
    assert e.details["follow_up_cleared"] is True and set(e.details["changes"]) == {"stage", "lost_reason", "next_follow_up_at"}
    r = ceo.patch(f"{BASE}/{lid}", json={"next_follow_up_at": iso(datetime.now(timezone.utc) + timedelta(days=1))}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "closed_no_follow_up"
    back = ceo.patch(f"{BASE}/{lid}", json={"stage": "contacted"}, headers=ORIGIN).json()  # reopened
    assert back["stage"] == "contacted" and back["lost_reason"] is None


def test_follow_up_only_change_is_its_own_action(ceo, db):
    lead = new(ceo, name="Follow Up Only")
    when = datetime.now(timezone.utc) + timedelta(days=3)
    r = ceo.patch(f"{BASE}/{lead['id']}", json={"next_follow_up_at": iso(when), "next_follow_up_note": "Call back"}, headers=ORIGIN)
    assert r.status_code == 200
    assert set(last(db, "lead.follow_up_set").details["changes"]) == {"next_follow_up_at", "next_follow_up_note"}


def test_follow_up_filters_use_company_time_zone(ceo, db):
    now = datetime.now(timezone.utc)
    end_of_today_cairo = now.astimezone(CAIRO).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    later_today = now + (end_of_today_cairo - now) / 2
    a = new(ceo, name="FU Overdue", next_follow_up_at=iso(now - timedelta(hours=1)))
    b = new(ceo, name="FU Today", next_follow_up_at=iso(later_today))
    c = new(ceo, name="FU Next Week", next_follow_up_at=iso(end_of_today_cairo + timedelta(days=3)))
    d = new(ceo, name="FU None")
    names = lambda f: {x["name"] for x in ceo.get(BASE, params={"follow_up": f, "q": "FU ", "limit": 200}).json()["items"]}  # noqa: E731
    assert names("overdue") == {"FU Overdue"}
    assert names("today") == {"FU Today"}
    assert names("week") == {"FU Today", "FU Next Week"}
    assert names("none") == {"FU None"}
    s = ceo.get(f"{BASE}/summary").json()
    assert s["follow_ups_overdue"] >= 1 and s["follow_ups_today"] >= 1 and s["timezone"] == "Africa/Cairo"
    assert [x["name"] for x in s["due"]][:2] == ["FU Overdue", "FU Today"]
    sorted_names = [x["name"] for x in ceo.get(BASE, params={"q": "FU ", "sort": "follow_up"}).json()["items"]]
    assert sorted_names == ["FU Overdue", "FU Today", "FU Next Week", "FU None"]
    for x in (a, b, c, d):
        ceo.delete(f"{BASE}/{x['id']}", headers=ORIGIN)


# ---------- list / pipeline ----------

def test_list_filters_and_pipeline(ceo):
    new(ceo, name="Pipe A", stage="qualified", estimated_value="1000", currency="USD", source="referral")
    new(ceo, name="Pipe B", stage="qualified", estimated_value="500.25", currency="USD")
    new(ceo, name="Pipe C", stage="proposal", estimated_value="20000", currency="EGP", city="Mansoura")
    page = ceo.get(BASE, params={"stage": "qualified,proposal", "q": "pipe"}).json()
    assert page["total"] == 3
    assert {x["name"] for x in ceo.get(BASE, params={"stage": "open", "q": "pipe"}).json()["items"]} == {"Pipe A", "Pipe B", "Pipe C"}
    assert ceo.get(BASE, params={"stage": "qualified,bogus"}).json()["detail"]["code"] == "invalid_stage"
    assert [x["name"] for x in ceo.get(BASE, params={"source": "referral", "q": "pipe"}).json()["items"]] == ["Pipe A"]
    assert [x["name"] for x in ceo.get(BASE, params={"q": "mansoura"}).json()["items"]] == ["Pipe C"]
    assert [x["name"] for x in ceo.get(BASE, params={"q": "pipe", "sort": "value"}).json()["items"]] == ["Pipe C", "Pipe A", "Pipe B"]
    assert [x["name"] for x in ceo.get(BASE, params={"q": "0100 765"}).json()["items"]] == ["Delta Clinics"]
    s = ceo.get(f"{BASE}/summary").json()
    assert s["stages"]["qualified"]["value"]["USD"] == "1500.25"
    assert s["open"] == sum(s["stages"][k]["count"] for k in ("new", "contacted", "qualified", "proposal"))
    assert ceo.get(BASE, params={"limit": 201}).status_code == 422


# ---------- activities ----------

def test_activities(ceo, db):
    lead = new(ceo, name="Activity Co")
    lid = lead["id"]
    r = ceo.post(f"{BASE}/{lid}/activities", json={"kind": "call", "body": "  Discussed scope  "}, headers=ORIGIN)
    assert r.status_code == 201 and r.json()["body"] == "Discussed scope" and r.json()["created_by"]["email"] == CEO[0]
    past = datetime.now(timezone.utc) - timedelta(days=2)
    ceo.post(f"{BASE}/{lid}/activities", json={"kind": "whatsapp", "body": "Sent prices", "occurred_at": iso(past)}, headers=ORIGIN)
    items = ceo.get(f"{BASE}/{lid}/activities").json()
    assert [x["kind"] for x in items] == ["call", "whatsapp"]  # newest first
    assert ceo.get(f"{BASE}/{lid}").json()["activities_count"] == 2
    future = ceo.post(f"{BASE}/{lid}/activities", json={"kind": "note", "body": "x", "occurred_at": iso(datetime.now(timezone.utc) + timedelta(days=1))}, headers=ORIGIN)
    assert future.status_code == 422 and future.json()["detail"]["code"] == "activity_in_future"
    assert ceo.post(f"{BASE}/{lid}/activities", json={"kind": "fax", "body": "x"}, headers=ORIGIN).status_code == 422
    assert ceo.post(f"{BASE}/{lid}/activities", json={"kind": "note", "body": "   "}, headers=ORIGIN).status_code == 422
    assert last(db, "lead.activity_added").details["kind"] == "whatsapp"
    aid = items[0]["id"]
    assert ceo.delete(f"{BASE}/{lid}/activities/{aid}", headers=ORIGIN).status_code == 204
    assert last(db, "lead.activity_deleted").details["body"] == "Discussed scope"
    assert ceo.delete(f"{BASE}/{lid}/activities/{aid}", headers=ORIGIN).status_code == 404
    other = new(ceo, name="Other Activity Co")
    assert ceo.delete(f"{BASE}/{other['id']}/activities/{items[1]['id']}", headers=ORIGIN).status_code == 404  # wrong lead
    # deleting the lead removes its activities
    assert ceo.delete(f"{BASE}/{lid}", headers=ORIGIN).status_code == 204
    db.expire_all()
    assert db.scalar(select(LeadActivity).where(LeadActivity.body == "Sent prices")) is None


# ---------- convert ----------

def test_convert_creates_client(ceo, db):
    lead = next(x for x in ceo.get(BASE, params={"q": "delta"}).json()["items"])
    r = ceo.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN)
    assert r.status_code == 200, r.text
    won = r.json()
    assert won["stage"] == "won" and won["converted_client"]["name"] == "Delta Clinics" and won["next_follow_up_at"] is None
    c = ceo.get(f"/api/v1/clients/{won['converted_client']['id']}").json()
    assert c["email"] == "hany@deltaclinics.com" and c["phone"] == "+201007654321" and c["source"] == "social_media"
    assert c["notes"].startswith("الخدمة المطلوبة: Booking website")  # CEO account language is Arabic (default) and c["owner"]["email"] == CEO[0]
    e = last(db, "lead.converted")
    assert e.details["client_created"] is True and e.details["changes"]["stage"] == ["new", "won"]
    assert last(db, "client.created").details["from_lead"] == lead["id"]
    # once converted: no second conversion, stage locked to won
    assert ceo.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN).json()["detail"]["code"] == "lead_already_converted"
    assert ceo.patch(f"{BASE}/{lead['id']}", json={"stage": "proposal"}, headers=ORIGIN).json()["detail"]["code"] == "lead_converted"
    assert ceo.patch(f"{BASE}/{lead['id']}", json={"notes": "Signed"}, headers=ORIGIN).status_code == 200


def test_convert_duplicate_offers_existing_then_links(ceo, db):
    lead = new(ceo, name="delta clinics", email="other@deltaclinics.com")  # same company name, other case
    r = ceo.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "name_taken"
    existing = r.json()["detail"]["client"]
    assert existing["name"] == "Delta Clinics"
    # (Phase 11b: a second lead with an email that another lead has is refused, so the client here has its own email.)
    branch = ceo.post("/api/v1/clients", json={"name": "Delta Branch HQ", "email": "branch@deltaclinics.com"}, headers=ORIGIN).json()
    lead2 = new(ceo, name="Delta Branch 2", email="BRANCH@deltaclinics.com")
    r2 = ceo.post(f"{BASE}/{lead2['id']}/convert", headers=ORIGIN)
    assert r2.status_code == 409 and r2.json()["detail"]["code"] == "email_taken" and r2.json()["detail"]["client"]["id"] == branch["id"]
    linked = ceo.post(f"{BASE}/{lead['id']}/convert", json={"client_id": existing["id"]}, headers=ORIGIN).json()
    assert linked["converted_client"]["id"] == existing["id"] and linked["stage"] == "won"
    assert last(db, "lead.converted").details["client_created"] is False
    bad = ceo.post(f"{BASE}/{lead2['id']}/convert", json={"client_id": "00000000-0000-0000-0000-000000000000"}, headers=ORIGIN)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "invalid_client"
    db.expire_all()
    assert db.scalar(select(Lead.stage).where(Lead.id == lead2["id"])) == "new"  # nothing changed on failure


def test_deleting_client_keeps_converted_lead(ceo, db):
    lead = new(ceo, name="Short Lived Client Co")
    won = ceo.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN).json()
    assert ceo.delete(f"/api/v1/clients/{won['converted_client']['id']}", headers=ORIGIN).status_code == 204
    after = ceo.get(f"{BASE}/{lead['id']}").json()
    assert after["stage"] == "won" and after["converted_client"] is None and after["converted_at"] is not None
    # converting again is allowed now that the client is gone
    assert ceo.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN).status_code == 200


def test_inactive_owner_not_carried_to_client(ceo, db):
    viewer_id = db.scalar(select(User.id).where(User.email == VIEWER[0]))
    lead = new(ceo, name="Owner Gone Co", owner_user_id=str(viewer_id))
    db.execute(update(User).where(User.id == viewer_id).values(is_active=False))
    db.commit()
    try:
        won = ceo.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN).json()
        assert ceo.get(f"/api/v1/clients/{won['converted_client']['id']}").json()["owner"] is None
    finally:
        db.execute(update(User).where(User.id == viewer_id).values(is_active=True))
        db.commit()


# ---------- update / delete / permissions / dashboard ----------

def test_update_validation_and_no_change(ceo, db):
    lead = new(ceo, name="Validate Co")
    for body, code in [({"name": None}, "required"), ({"stage": None}, "required"), ({"phone": "abc"}, "invalid_phone")]:
        r = ceo.patch(f"{BASE}/{lead['id']}", json=body, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["detail"]["code"] == code
    db.expire_all()
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1))
    ceo.patch(f"{BASE}/{lead['id']}", json={"name": "Validate Co", "email": None}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1)) == before
    assert ceo.get(f"{BASE}/not-a-uuid").status_code == 404
    assert ceo.delete(f"{BASE}/{lead['id']}", headers=ORIGIN).status_code == 204
    assert last(db, "lead.deleted").details["name"] == "Validate Co"


def test_permissions(url, ceo):
    lead = new(ceo, name="Perm Co")
    v = client(url, VIEWER)
    assert v.get(BASE).status_code == 200 and v.get(f"{BASE}/{lead['id']}/activities").status_code == 200
    assert v.post(BASE, json={"name": "No"}, headers=ORIGIN).status_code == 403
    assert v.patch(f"{BASE}/{lead['id']}", json={"stage": "contacted"}, headers=ORIGIN).status_code == 403
    assert v.post(f"{BASE}/{lead['id']}/activities", json={"kind": "note", "body": "x"}, headers=ORIGIN).status_code == 403
    assert v.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/{lead['id']}", headers=ORIGIN).status_code == 403
    assert client(url).get(BASE).status_code == 401
    s = client(url, SALES)  # may manage leads but not clients
    assert s.patch(f"{BASE}/{lead['id']}", json={"stage": "contacted"}, headers=ORIGIN).status_code == 200
    r = s.post(f"{BASE}/{lead['id']}/convert", headers=ORIGIN)
    assert r.status_code == 403
    assert s.get("/api/v1/clients").status_code == 403


def test_dashboard_leads_block(ceo, url):
    d = ceo.get("/api/v1/dashboard/summary").json()["leads"]
    s = ceo.get(f"{BASE}/summary").json()
    assert d["open"] == s["open"] and d["follow_ups_overdue"] == s["follow_ups_overdue"] and d["open_value"] == s["open_value"]
    assert client(url, VIEWER).get("/api/v1/dashboard/summary").json()["leads"]["open"] == s["open"]
    assert client(url, SALES).get("/api/v1/dashboard/summary").json()["clients"] is None


def test_company_timezone_setting():
    assert Settings(company_timezone="Asia/Riyadh").company_tz == ZoneInfo("Asia/Riyadh")
    with pytest.raises(ValueError):
        Settings(company_timezone="Mars/Base")
