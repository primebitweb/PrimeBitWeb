"""Phase 13.3: the lead generation report — found, contacted, replied, won; messages; campaigns; industries and cities."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.core.lead_report import build, summary_lines
from app.main import create_app
from app.models import Agent, Lead, LeadCampaign, OutboundMessage
from tests.conftest import needs_db, temp_database

pytestmark = needs_db
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_lead_report") as u:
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
        for m in (OutboundMessage, Lead, LeadCampaign):
            s.execute(delete(m))
        s.commit()
        yield s
    eng.dispose()


def settings(url):
    return Settings(app_env="test", database_url=url, workflow_worker=False)


def data(db):
    now = datetime.now(timezone.utc)
    camp = LeadCampaign(name="عيادات المنصورة", goal="no_website", country="EG", city="mansoura", min_lon=Decimal("31.33"), min_lat=Decimal("31.0"),
                        max_lon=Decimal("31.43"), max_lat=Decimal("31.08"), industries=["medical"], imported_count=8)
    db.add(camp)
    db.flush()
    laila = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    stages = ["new", "new", "contacted", "contacted", "responded", "proposal", "won", "lost"]
    leads = []
    for i, st in enumerate(stages):
        x = Lead(name=f"عيادة {i}", source="public_data", stage=st, industry="Clinics & dentists", city="Mansoura", campaign_id=camp.id,
                 lost_reason="no budget" if st == "lost" else None, priority="high" if i == 0 else "normal",
                 email=f"c{i}@clinic.example", next_follow_up_at=now - timedelta(days=1) if st == "contacted" else None)
        db.add(x)
        leads.append(x)
    old = Lead(name="قديم", source="referral", stage="won", industry="Restaurants & cafés", city="Cairo")
    db.add(old)
    db.flush()
    old.created_at = now - timedelta(days=90)
    for x in leads[2:7]:   # written to: contacted x2, responded, proposal, won
        db.add(OutboundMessage(kind="outreach", status="sent", agent_id=laila.id, lead_id=x.id, to_email=x.email, subject="s", body="b" * 30,
                               sent_at=now, auto=x is leads[2]))
    db.add(OutboundMessage(kind="outreach", status="pending_approval", agent_id=laila.id, lead_id=leads[1].id, to_email=leads[1].email))
    db.add(OutboundMessage(kind="outreach", status="rejected", agent_id=laila.id, lead_id=leads[0].id, to_email=leads[0].email))
    db.commit()
    return camp


def test_report_numbers(url, db):
    data(db)
    s = settings(url)
    today = datetime.now(s.company_tz).date()
    r = build(db, s, today - timedelta(days=29), today)
    t = r["totals"]
    assert (t["found"], t["contacted"], t["replied"], t["won"], t["lost"]) == (8, 5, 3, 1, 1)   # the 90-day-old lead is not in the period
    assert t["contact_rate"] == 62.5 and t["reply_rate"] == 60.0 and t["win_rate"] == 12.5
    assert r["by_source"] == {"public_data": 8}
    ind = r["by_industry"][0]
    assert ind["name"] == "Clinics & dentists" and ind["ranked"] and ind["reply_rate"] == 60.0
    m = r["messages"]
    assert m["sent"] == 5 and m["automatic"] == 1 and m["by_kind"] == {"outreach": 5} and m["waiting_approval"] == 1
    assert m["by_employee"][0]["key"] == "sales-manager" and m["not_sent"] == {"rejected": 1}
    assert (m["leads_written"], m["leads_replied"], m["reply_rate"]) == (5, 3, 60.0)
    c = r["campaigns"][0]
    assert (c["found"], c["contacted"], c["replied"], c["won"]) == (8, 5, 3, 1) and r["by_goal"]["no_website"]["found"] == 8
    n = r["now"]
    assert n["pipeline"]["won"] == 2 and n["follow_ups_overdue"] == 2 and n["high_priority_new"] == 1
    assert n["not_contacted"] == 2 and n["not_contacted_with_email"] == 2
    lines = summary_lines(r, "ar")
    assert lines[0].startswith("عملاء جداد: 8") and any("Clinics & dentists" in x for x in lines)
    # the whole year counts the old lead too
    assert build(db, s, today - timedelta(days=365), today)["totals"]["found"] == 9


def test_api_and_weekly_workflow(url, db):
    data(db)
    c = TestClient(create_app(settings(url)))
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 200
    r = c.get("/api/v1/reports/leads").json()
    assert r["totals"]["found"] == 8 and (datetime.fromisoformat(r["period"]["to"]) - datetime.fromisoformat(r["period"]["from"])).days == 29
    assert c.get("/api/v1/reports/leads", params={"from": "2026-12-31", "to": "2026-01-01"}).json()["detail"]["code"] == "period_invalid"
    v = TestClient(create_app(settings(url)))
    assert v.post("/api/v1/auth/login", json={"email": VIEWER[0], "password": VIEWER[1]}, headers=ORIGIN).status_code == 200
    assert v.get("/api/v1/reports/leads").status_code in (200, 403)
    # the weekly workflow step
    from app.workflows.definitions import parse_steps
    from app.workflows.engine import _leads_report

    wf = c.get("/api/v1/workflows/leads-weekly").json()
    assert wf["trigger"] == "weekly" and [s["type"] for s in wf["steps"]] == ["leads_report", "notify"]
    step = parse_steps(wf["steps"], agents=set())[0]
    owner = db.scalar(select(__import__("app.models", fromlist=["User"]).User).where(__import__("app.models", fromlist=["User"]).User.email == CEO[0]))

    class Ctx:
        settings = settings(url)

    out = _leads_report(db, Ctx, owner, step)
    assert out["attention"] is True and out["found"] == 8 and "عملاء جداد: 8" in out["report_ar"]
