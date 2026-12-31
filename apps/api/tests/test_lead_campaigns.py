"""Phase 13.1: lead campaigns in public data (Overture Maps places, read from local GeoParquet here)."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import duckdb
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.api.v1 import lead_campaigns as api
from app.cli import create_user
from app.core import lead_finder as lf
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, DoNotContact, Lead, LeadCampaign, LeadFinding, Notification
from tests.conftest import needs_db, temp_database

pytestmark = needs_db
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
C = "/api/v1/lead-campaigns"
SITE = {"port": 0}


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = (b"<html><head><title>Old shop</title><meta name='generator' content='WordPress 5.2'></head>"
                b"<body><h1>Shop</h1><footer>&copy; 2019</footer></body></html>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def places(path: str, site: str) -> None:
    """A small Overture-shaped places file around Mansoura (and one far away)."""
    rows = [
        # id, name, basic_category, taxonomy primary, hierarchy, confidence, status, websites, socials, emails, phones, lon, lat
        ("p1", "مطعم الأمل", "restaurant", "restaurant", ["eat_and_drink", "restaurant"], 0.9, "open", None,
         ["https://www.facebook.com/amal.rest"], None, ["+20 50 2345678"], 31.38, 31.04),
        ("p2", "كافيه النيل", "cafe", "cafe", ["eat_and_drink", "cafe"], 0.8, "open", None, None, ["info@nilecafe.example"], ["0502345679"], 31.39, 31.05),
        ("p3", "عيادة د. سارة للأسنان", "dentist", "dentist", ["health", "dentist"], 0.95, "open", [site], None, None, ["+20 50 2345680"], 31.37, 31.03),
        ("p4", "مطعم مقفول", "restaurant", "restaurant", ["eat_and_drink", "restaurant"], 0.9, "permanently_closed", None, None, None,
         ["+20 50 2345681"], 31.38, 31.045),
        ("p5", "مطعم من غير تواصل", "restaurant", "restaurant", ["eat_and_drink", "restaurant"], 0.9, "open", None, None, None, None, 31.38, 31.046),
        ("p6", "وكالة إبداع للتسويق", "marketing_agency", "marketing_agency", ["business", "marketing_agency"], 0.85, "open",
         ["https://ebdaa.example"], None, None, ["+20 50 2345682"], 31.385, 31.041),
        ("p7", "صالون لمسة", "beauty_salon", "beauty_salon", ["beauty", "beauty_salon"], 0.4, "open", None, None, None, ["+20 50 2345683"], 31.38, 31.03),
        ("p8", "مطعم ممنوع", "restaurant", "restaurant", ["eat_and_drink", "restaurant"], 0.9, "open", None, None, None, ["+20 50 2345684"], 31.38, 31.031),
        ("p9", "مطعم في الرياض", "restaurant", "restaurant", ["eat_and_drink", "restaurant"], 0.9, "open", None, None, None, ["+966 11 234 5678"], 46.7, 24.7),
        ("p10", "بنك", "bank", "bank", ["finance", "bank"], 0.9, "open", None, None, None, None, 31.38, 31.04),
    ]
    con = duckdb.connect()
    con.execute("""CREATE TABLE t (id VARCHAR, names STRUCT("primary" VARCHAR), basic_category VARCHAR,
                   taxonomy STRUCT("primary" VARCHAR, hierarchy VARCHAR[], alternates VARCHAR[]), confidence DOUBLE, operating_status VARCHAR,
                   websites VARCHAR[], socials VARCHAR[], emails VARCHAR[], phones VARCHAR[],
                   addresses STRUCT(freeform VARCHAR, locality VARCHAR, postcode VARCHAR, region VARCHAR, country VARCHAR)[],
                   bbox STRUCT(xmin DOUBLE, xmax DOUBLE, ymin DOUBLE, ymax DOUBLE))""")
    for r in rows:
        con.execute("INSERT INTO t VALUES (?, {'primary': ?}, ?, {'primary': ?, 'hierarchy': ?, 'alternates': []}, ?, ?, ?, ?, ?, ?, "
                    "[{'freeform': 'شارع الجمهورية', 'locality': 'Mansoura', 'postcode': NULL, 'region': NULL, 'country': 'EG'}], "
                    "{'xmin': ?, 'xmax': ?, 'ymin': ?, 'ymax': ?})",
                    [r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11], r[11], r[12], r[12]])
    con.execute(f"COPY t TO '{path}' (FORMAT parquet)")
    con.close()


@pytest.fixture(scope="module")
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_lead_campaigns") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def env(url, site, tmp_path, monkeypatch):
    f = tmp_path / "places.parquet"
    places(str(f), site)
    s = Settings(app_env="test", database_url=url, workflow_worker=False, overture_places_path=str(f), leads_data_dir=str(tmp_path / "cache"),
                 research_allow_private_hosts=True, leads_daily_import_limit=200)
    # run the background job right away, in this thread
    monkeypatch.setattr(lf, "start_job", lambda engine, settings, cid, kind, uid: lf.run_job(engine, settings, cid, kind, uid))
    eng = create_engine(url)
    with Session(eng) as db:
        for m in (LeadFinding, Lead, LeadCampaign, DoNotContact, Notification):
            db.execute(delete(m))
        db.add(DoNotContact(kind="phone", value="+20502345684", reason="asked"))
        db.commit()
        yield {"db": db, "s": s}
    eng.dispose()


def client(s, who=CEO):
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def test_options_and_rules(env):
    c = client(env["s"])
    o = c.get(f"{C}/options").json()
    assert {x["key"] for x in o["cities"]} >= {"mansoura", "cairo", "riyadh", "jeddah"} and o["goals"] == ["no_website", "improve_website", "partners"]
    assert o["daily_limit"] == 200 and {x["key"] for x in o["partners"]} == {"agencies", "software", "creative"}
    bad = c.post(C, json={"name": "x", "city": "mars"}, headers=ORIGIN)
    assert bad.status_code == 422
    assert c.post(C, json={"name": "x", "city": "mansoura", "goal": "partners", "industries": ["restaurants"]}, headers=ORIGIN).status_code == 422
    assert c.post(C, json={"name": "x", "city": "custom", "country": "EG", "area": [31, 31, 33, 33]}, headers=ORIGIN).status_code == 422   # too big
    v = client(env["s"], VIEWER)
    assert v.get(C).status_code == 200 and v.post(C, json={"name": "x", "city": "mansoura"}, headers=ORIGIN).status_code == 403


def test_scan_preview_import_no_website(env):
    db, s = env["db"], env["s"]
    c = client(s)
    camp = c.post(C, json={"name": "مطاعم المنصورة", "city": "mansoura", "industries": ["restaurants"]}, headers=ORIGIN).json()
    assert camp["code"].startswith("LCP-") and camp["country"] == "EG" and camp["goal"] == "no_website"
    r = c.post(f"{C}/{camp['id']}/scan", headers=ORIGIN)
    assert r.status_code == 202
    d = c.get(f"{C}/{camp['id']}").json()
    assert d["job"] == "idle" and d["release"] == "local"
    sc = d["scan"]
    assert sc["places"] == 8                                        # in the box, open; Riyadh and the closed one left out
    assert sc["industries"]["restaurants"] == {"total": 4, "without_website": 4, "with_website": 0, "reachable": 3}
    assert sc["industries"]["medical"]["with_website"] == 1 and sc["partners"]["agencies"]["total"] == 1
    assert sc["other_categories"][0] == {"category": "bank", "count": 1}
    # preview: changes nothing
    c.post(f"{C}/{camp['id']}/preview", headers=ORIGIN)
    pv = c.get(f"{C}/{camp['id']}").json()["preview"]
    names = [p["name"] for p in pv["places"]]
    assert names == ["كافيه النيل", "مطعم الأمل"] and pv["skipped"]["do_not_contact"] == 1   # no contact / closed / DNC left out
    assert pv["places"][0]["phone"] == "+20502345679" and pv["places"][0]["email"] == "info@nilecafe.example"
    assert db.scalar(select(Lead).where(Lead.campaign_id == camp["id"])) is None
    # import
    c.post(f"{C}/{camp['id']}/import", headers=ORIGIN)
    d = c.get(f"{C}/{camp['id']}").json()
    assert d["last_import"]["added"] == 2 and d["imported_count"] == 2 and d["preview"] is None
    lead = db.scalar(select(Lead).where(Lead.external_ref == "overture:p1"))
    assert lead.source == "public_data" and lead.stage == "new" and lead.city == "Mansoura" and lead.country == "Egypt" and lead.currency == "EGP"
    assert lead.website == "https://www.facebook.com/amal.rest" and lead.domain == "facebook.com/amal.rest" and lead.service == "New website"
    assert lead.score == 35 + 15 + 10 + 10 and lead.priority == "high" and "Overture Maps" in lead.notes
    # the lead can be edited and saved as it is (its source and Facebook page included)
    full = c.get(f"/api/v1/leads/{lead.id}").json()
    keep = {k: full[k] for k in ("name", "contact_name", "email", "phone", "website", "country", "city", "service", "notes", "industry",
                                 "next_action", "source", "currency")}
    r = c.patch(f"/api/v1/leads/{lead.id}", json={**keep, "notes": lead.notes + "\nchecked"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/leads", params={"source": "public_data"}).status_code == 200
    # again: nothing twice
    c.post(f"{C}/{camp['id']}/import", headers=ORIGIN)
    again = c.get(f"{C}/{camp['id']}").json()["last_import"]
    assert again["added"] == 0 and again["skipped"]["known"] == 2
    note = db.scalar(select(Notification).where(Notification.type == "leads.campaign_done").order_by(Notification.created_at.desc()))
    assert note is not None and note.link == f"/leads/campaigns/{camp['id']}"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "lead_campaign.imported")).details["added"] in (0, 2)


def test_improve_website_reads_the_sites(env):
    db, s = env["db"], env["s"]
    c = client(s)
    camp = c.post(C, json={"name": "عيادات بمواقع", "city": "mansoura", "goal": "improve_website", "industries": ["medical"]}, headers=ORIGIN).json()
    c.post(f"{C}/{camp['id']}/import", headers=ORIGIN)
    d = c.get(f"{C}/{camp['id']}").json()
    assert d["last_import"]["added"] == 1 and d["last_import"]["analyzed"] == 1
    lead = db.scalar(select(Lead).where(Lead.external_ref == "overture:p3"))
    assert lead.analysis["summary"]["reachable"] is True and lead.scored_by == "website analysis + campaign rules"
    assert any(r["factor"] == "Phone listed" for r in lead.score_reasons) and lead.service == "Website improvement"
    assert db.scalar(select(LeadFinding).where(LeadFinding.lead_id == lead.id)) is not None


def test_partners_limits_and_failures(env, monkeypatch):
    db, s = env["db"], env["s"]
    c = client(s)
    camp = c.post(C, json={"name": "وكالات", "city": "mansoura", "goal": "partners", "per_run_limit": 1}, headers=ORIGIN).json()
    c.post(f"{C}/{camp['id']}/import", headers=ORIGIN)
    lead = db.scalar(select(Lead).where(Lead.external_ref == "overture:p6"))
    assert lead.industry == "Marketing & advertising agencies" and lead.service.startswith("Partnership") and lead.score == 30 + 15 + 15
    # paused, daily limit, emergency stop, busy
    c.patch(f"{C}/{camp['id']}", json={"is_active": False}, headers=ORIGIN)
    assert c.post(f"{C}/{camp['id']}/import", headers=ORIGIN).json()["detail"]["code"] == "campaign_paused"
    c.patch(f"{C}/{camp['id']}", json={"is_active": True, "total_limit": 1}, headers=ORIGIN)
    assert c.post(f"{C}/{camp['id']}/import", headers=ORIGIN).json()["detail"]["code"] == "limit_reached"
    # a reading problem is saved on the campaign, not raised
    def boom(settings, c):
        raise lf.FinderError("overture_unreachable", "Could not read Overture's release list: URLError")
    monkeypatch.setattr(lf, "area_file", boom)
    other = c.post(C, json={"name": "x", "city": "cairo"}, headers=ORIGIN).json()
    c.post(f"{C}/{other['id']}/scan", headers=ORIGIN)
    d = c.get(f"{C}/{other['id']}").json()
    assert d["job"] == "failed" and d["job_error"].startswith("overture_unreachable")
    db.execute(update(LeadCampaign).where(LeadCampaign.id == other["id"]).values(job="scanning", job_error=None, job_started_at=lf.datetime.now(lf.timezone.utc)))
    db.commit()
    assert c.post(f"{C}/{camp['id']}/scan", headers=ORIGIN).json()["detail"]["code"] == "lead_job_busy"
    assert c.delete(f"{C}/{camp['id']}", headers=ORIGIN).status_code == 204
    db.expire_all()
    assert db.get(Lead, lead.id) is not None and db.get(Lead, lead.id).campaign_id is None   # the leads stay


def test_latest_release_and_pilot(env, monkeypatch, capsys):
    class R:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self.body

    monkeypatch.setattr(lf.urllib.request, "urlopen", lambda url, timeout: R(b'{"latest": "2026-12-16.0"}'))
    assert lf.latest_release() == "2026-12-16.0"
    monkeypatch.setattr(lf.urllib.request, "urlopen", lambda url, timeout: R(b'{"latest": "../etc"}'))
    with pytest.raises(lf.FinderError):
        lf.latest_release()
    from app import cli

    monkeypatch.setattr("app.core.config.get_settings", lambda: env["s"])
    assert cli.main(["leads-pilot", "--city", "mansoura"]) == 0
    printed = capsys.readouterr().out
    assert "8 open places" in printed and "Restaurants & cafés" in printed and "Marketing & advertising agencies" in printed
