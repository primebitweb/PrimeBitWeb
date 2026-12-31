"""Phase 11b.2: website analysis — measured, verified findings with their page; a suggested score from fixed rules;
re-running replaces them; Omar's opinions saved separately as AI assessments. No AI is called."""

import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.core.lead_analysis import analyze
from app.main import create_app
from app.models import AgentTask, AIRun, AuditLog, DoNotContact, Lead, LeadActivity, LeadFinding
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/leads"

OLD_STORE = """<!doctype html><html lang="ar"><head><title>متجر الورد</title>
<link rel="stylesheet" href="/wp-content/themes/flora/style.css"><script src="/wp-content/plugins/woocommerce/assets/wc.js?ver=8.1.0"></script>
<script src="/a.js"></script><script src="/b.js"></script><script src="/c.js"></script><script src="/d.js"></script><script src="/e.js"></script>
</head><body><h1>ورد طبيعي</h1><h1>عروض</h1><img src="/1.jpg"><img src="/2.jpg"><img src="/3.jpg">
<a href="/shop">المتجر</a> <a href="/cart">السلة</a> <a href="https://wa.me/201000000000">واتساب</a> <a href="tel:+201000000000">اتصل</a>
<a href="https://instagram.com/flora">انستجرام</a><footer>© 2019 متجر الورد</footer></body></html>"""
GOOD_SITE = """<!doctype html><html lang="en"><head><title>Good Co</title><meta name="viewport" content="width=device-width">
<meta name="description" content="We do good things"><link rel="canonical" href="/"><meta property="og:title" content="Good">
<script async src="https://www.googletagmanager.com/gtag/js"></script></head><body><h1>Good</h1>
<a href="mailto:hi@good.example">Email</a><footer>Copyright 2026</footer></body></html>"""


class Site(BaseHTTPRequestHandler):
    pages = {"/": OLD_STORE, "/shop": "<html><head><title>shop</title></head><body>shop</body></html>",
             "/good/": GOOD_SITE}

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/robots.txt":
            return self._send(404, "", "text/plain")
        if self.path in self.pages:
            return self._send(200, self.pages[self.path], "text/html; charset=utf-8")
        return self._send(404, "no", "text/html")

    def _send(self, status, text, ctype):
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Powered-By", "PHP/7.4.33")
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture(scope="module")
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_lead_analysis") as u:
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
        for m in (LeadFinding, LeadActivity, AgentTask, Lead, DoNotContact):
            s.execute(delete(m))
        s.commit()
        yield s
    eng.dispose()


@pytest.fixture(scope="module")
def ceo(url):
    c = TestClient(create_app(Settings(app_env="test", database_url=url, workflow_worker=False, research_allow_private_hosts=True)))
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 200
    return c


def test_measured_facts_and_suggested_score(site):
    r = analyze(site + "/", lang="ar", allow_private=True, now=datetime(2026, 12, 30, tzinfo=timezone.utc))
    keys = {f["check_key"]: f for f in r["findings"]}
    assert all(f["basis"] == "verified" and f["source_url"].startswith(site) for f in r["findings"])
    assert {"site.https", "site.wordpress", "site.woocommerce", "site.viewport", "site.seo", "site.year", "site.contact",
            "site.cart", "site.speed", "site.powered", "site.blocking"} <= set(keys)
    assert "HTTPS" in keys["site.https"]["statement"] and "مش شغال" in keys["site.https"]["statement"]
    assert "ووكومرس 8.1.0" in keys["site.woocommerce"]["statement"]
    assert "2019" in keys["site.year"]["statement"] and "PHP/7.4.33" in keys["site.powered"]["statement"]
    assert "واتساب" in keys["site.contact"]["statement"] and "instagram" in keys["site.contact"]["statement"]
    s = r["summary"]
    assert s["woocommerce"] and s["wordpress"] and not s["viewport"] and s["copyright_year"] == 2019 and not s["https"]
    points = {x["factor"]: x["points"] for x in r["suggested"]["reasons"]}
    assert points == {"HTTPS ناقص": 10, "متجر ووكومرس": 25, "بطء في الموقع": 10, "مش مظبوط على الموبايل": 15,
                      "أساسيات SEO ناقصة": 10, "الموقع شكله مش متابَع": 10, "يتوصل له بطرق عامة": 10}
    assert r["suggested"]["score"] == 90 and all(x["basis"] == "verified" for x in r["suggested"]["reasons"])


def test_good_site_scores_low_and_english(site):
    r = analyze(site + "/good/", lang="en", allow_private=True, now=datetime(2026, 12, 30, tzinfo=timezone.utc))
    keys = {f["check_key"]: f["statement"] for f in r["findings"]}
    assert keys["site.seo"].startswith("SEO basics present") and keys["site.viewport"] == "Has a meta viewport for phones"
    assert "Google Analytics" in keys["site.analytics"] and "email" in keys["site.contact"]
    assert {x["factor"] for x in r["suggested"]["reasons"]} == {"HTTPS", "Reachable through public channels"}  # the test site is plain http
    assert r["suggested"]["score"] == 20


def test_unreachable_site_is_a_fact_not_a_guess():
    r = analyze("http://127.0.0.1:9/", lang="en", allow_private=True)
    assert [f["check_key"] for f in r["findings"]] == ["site.reachable"] and r["suggested"]["score"] is None
    assert analyze("http://127.0.0.1:9/", lang="en")["findings"][0]["statement"].startswith("The website did not open")


def test_analyze_endpoint_saves_replaces_and_limits(ceo, db, site):
    lead = ceo.post(BASE, json={"name": "Flora", "website": "https://flora.example"}, headers=ORIGIN).json()
    db.execute(update(Lead).where(Lead.id == lead["id"]).values(website=site + "/"))   # the screens accept public names only
    db.commit()
    manual = ceo.post(f"{BASE}/{lead['id']}/findings", json={"area": "business", "basis": "estimate", "statement": "Two shops"}, headers=ORIGIN)
    assert manual.status_code == 201
    r = ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["analysis"]["suggested"]["score"] == 90 and d["analyzed_at"] and d["findings_count"] >= 12
    first = db.scalar(select(LeadFinding.id).where(LeadFinding.check_key == "site.https"))
    again = ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "too_soon" and again.json()["detail"]["retry_after_seconds"] > 0
    db.execute(update(Lead).where(Lead.id == lead["id"]).values(analyzed_at=datetime(2026, 1, 1, tzinfo=timezone.utc)))
    db.commit()
    assert ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN).status_code == 200
    db.expire_all()
    rows = db.scalars(select(LeadFinding).where(LeadFinding.lead_id == lead["id"])).all()
    assert first not in {x.id for x in rows}                                   # replaced, not doubled
    assert len([x for x in rows if x.check_key == "site.https"]) == 1
    assert any(x.statement == "Two shops" for x in rows)                        # people's findings stay
    assert db.scalar(select(AuditLog.details).where(AuditLog.action == "lead.analyzed"))["suggested_score"] == 90
    # Use the suggestion as the score (the reasons add up)
    sug = d["analysis"]["suggested"]
    assert ceo.put(f"{BASE}/{lead['id']}/score", json={"reasons": sug["reasons"]}, headers=ORIGIN).json()["score"] == 90


def test_analyze_needs_website_and_respects_do_not_contact(ceo, db, site):
    no_site = ceo.post(BASE, json={"name": "No site"}, headers=ORIGIN).json()
    assert ceo.post(f"{BASE}/{no_site['id']}/analyze", headers=ORIGIN).json()["detail"]["code"] == "no_website"
    blocked = ceo.post(BASE, json={"name": "Blocked", "website": "https://blocked-shop.example"}, headers=ORIGIN).json()
    ceo.post("/api/v1/do-not-contact", json={"kind": "domain", "value": "blocked-shop.example"}, headers=ORIGIN)
    assert ceo.post(f"{BASE}/{blocked['id']}/analyze", headers=ORIGIN).json()["detail"]["code"] == "do_not_contact"


def test_omar_research_saved_as_ai_assessment(ceo, db):
    lead = ceo.post(BASE, json={"name": "Honey"}, headers=ORIGIN).json()
    assert ceo.post(f"{BASE}/{lead['id']}/findings/from-research", headers=ORIGIN).json()["detail"]["code"] == "no_research"
    from app.models import Agent

    omar = db.scalar(select(Agent).where(Agent.key.like("%research%")))
    t = AgentTask(agent_id=omar.id if omar else None, kind="lead_research", status="succeeded", lead_id=lead["id"],
                  finished_at=datetime(2026, 12, 29, tzinfo=timezone.utc),
                  report={"summary": "متجر عسل على ووكومرس", "opportunities": [
                      {"service": "بوابة دفع", "why": "الدفع عند الاستلام بس", "source": "https://honey.example/shop"},
                      {"service": "تحسين السرعة"}, "bad item"]})
    db.add(t)
    db.commit()
    r = ceo.post(f"{BASE}/{lead['id']}/findings/from-research", headers=ORIGIN).json()
    assert r["added"] == 3 and r["task"].startswith("AGT-")
    items = ceo.get(f"{BASE}/{lead['id']}/findings").json()
    assert {i["basis"] for i in items} == {"ai_assessment"}
    pay = next(i for i in items if i["statement"].startswith("بوابة دفع"))
    assert pay["source_url"] == "https://honey.example/shop" and (pay["agent"] is not None) == (omar is not None)
    assert ceo.post(f"{BASE}/{lead['id']}/findings/from-research", headers=ORIGIN).json() == {"task": r["task"], "added": 0, "already": 3}
    _ = AIRun  # the report is read from the database: no AI call, no tokens


def test_retry_right_away_when_the_site_did_not_open_or_the_address_changed(ceo, db, site):
    lead = ceo.post(BASE, json={"name": "Down for a while", "website": "https://down.example"}, headers=ORIGIN).json()
    db.execute(update(Lead).where(Lead.id == lead["id"]).values(website="http://127.0.0.1:9/"))   # nothing listens there
    db.commit()
    first = ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN).json()
    assert first["analysis"]["summary"]["reachable"] is False
    # The site did not open: trying again at once is allowed (here it still does not open).
    assert ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN).status_code == 200
    # The address is corrected: analysed at once, and now the site opens.
    db.execute(update(Lead).where(Lead.id == lead["id"]).values(website=site + "/"))
    db.commit()
    fixed = ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN).json()
    assert fixed["analysis"]["summary"]["reachable"] is True and fixed["analysis"]["website"] == site + "/"
    assert db.scalar(select(LeadFinding).where(LeadFinding.lead_id == lead["id"], LeadFinding.check_key == "site.reachable")) is None
    # A site that was read: the 10-minute wait applies again.
    assert ceo.post(f"{BASE}/{lead['id']}/analyze", headers=ORIGIN).json()["detail"]["code"] == "too_soon"
