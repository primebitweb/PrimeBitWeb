"""Phase 9.3: the Sales Researcher (Omar) — reading a lead's public website safely, research and qualification.

Two local servers: a small business website (robots.txt, pages, a redirect to a private address) and a
FreeLLMAPI stand-in that cites one real page and one page that was never read.
"""

import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.ai import webcheck
from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AgentMemory, AgentTask, AIRun, ApprovalRequest, Lead, LeadActivity, Notification
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

KEY = "freellmapi-" + "ab" * 24
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
ORIGIN = {"Origin": "http://localhost:3000"}
SR = "/api/v1/agents/sales-researcher"
SR_TOOLS = ["leads.pipeline", "lead.detail", "website.check"]

HOME = """<!doctype html><html lang="ar"><head><title>متجر العسل الطبيعي</title>
<meta name="description" content="عسل سدر وزهور من الجبل">
<link rel="stylesheet" href="/wp-content/themes/x/style.css"><script src="/wp-content/plugins/woocommerce/a.js"></script>
<script>var secret = "do not read scripts";</script></head><body>
<h1>عسل طبيعي 100%</h1><p>نوصل لكل محافظات مصر. الدفع عند الاستلام فقط.</p>
<a href="/about">من نحن</a> <a href="/shop">المتجر</a> <a href="/private/contact">تواصل معنا</a>
<a href="https://wa.me/201000000000">واتساب</a> <a href="https://www.facebook.com/honey">فيسبوك</a>
<a href="https://elsewhere.example/about">about elsewhere</a></body></html>"""
PAGES = {
    "/": HOME,
    "/about": "<html><head><title>من نحن</title></head><body><h1>من نحن</h1><p>شركة عائلية من 2015 في المنصورة.</p></body></html>",
    "/shop": "<html><head><title>المتجر</title></head><body><h2>عسل سدر 1 كيلو</h2><p>السعر 650 جنيه</p></body></html>",
    "/private/contact": "<html><body>should never be read</body></html>",
}


class Site(BaseHTTPRequestHandler):
    hits: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Site.hits.append((self.path, self.headers.get("User-Agent")))
        if self.path == "/robots.txt":
            return self._send(200, "User-agent: *\nDisallow: /private\n", "text/plain")
        if self.path == "/redirect-private":
            self.send_response(302)
            self.send_header("Location", "http://10.0.0.1/")
            self.end_headers()
            return None
        if self.path == "/logo.png":
            return self._send(200, "PNG...", "image/png")
        if self.path in PAGES:
            return self._send(200, PAGES[self.path], "text/html; charset=utf-8")
        return self._send(404, "no", "text/html")

    def _send(self, status, text, ctype):
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Model(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Model.seen.append(body)
        user = body["messages"][-1]["content"]
        page = re.findall(r'"url":"(http://127\.0\.0\.1:\d+/about)"', user)
        report = {
            "summary": "متجر عسل على ووكومرس من غير دفع إلكتروني.",
            "facts": [{"fact": "شركة عائلية من 2015", "source": page[0] if page else None},
                      {"fact": "عندهم فرع في الرياض", "source": "https://invented.example/riyadh"},
                      {"fact": "بيبيعوا عسل", "source": "lead record"}],
            "qualification": {"Fit": {"level": "STRONG", "evidence": "متجر ووكومرس", "source": page[0] if page else None},
                              "need": {"level": "strong", "evidence": "الدفع عند الاستلام بس"},
                              "budget": "some", "decision makers": {"level": "unknown"}, "timing": {"level": "none"}},
            "opportunities": [{"service": "بوابة دفع إلكتروني", "why": "الدفع عند الاستلام بس"}, "تحسين سرعة الموقع"],
            "questions": ["مين بيدير الموقع؟"],
            "proposed_actions": [{"action": "client.contact", "title": "كلمهم", "target": "x@y.example", "content": "أهلاً"}],
        }
        if "QUESTION FROM THE CEO" in user:
            report["answer"] = "فيه عميل واحد محتاج دفع إلكتروني."
        raw = json.dumps({"model": "openai/gpt-oss-20b", "choices": [{"message": {"role": "assistant", "content": json.dumps(report, ensure_ascii=False)},
                          "finish_reason": "stop"}], "usage": {"prompt_tokens": 900, "completion_tokens": 300, "total_tokens": 1200}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture(scope="module")
def site():
    srv = serve(Site)
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def model():
    srv = serve(Model)
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(autouse=True)
def reset():
    Site.hits.clear()
    Model.seen.clear()


# ---------- reading pages safely (no database needed, but kept with the employee's tests) ----------

@pytest.mark.parametrize("url", [
    "http://localhost/", "http://127.0.0.1/", "http://[::1]/", "http://10.1.2.3/", "http://192.168.1.10/",
    "http://172.16.0.5/", "http://169.254.169.254/latest/meta-data/", "http://100.64.0.1/", "http://0.0.0.0/",
    "file:///etc/passwd", "ftp://example.com/", "http://user:pass@example.com/", "http://example.com:8080/",
    "http://does-not-exist.invalid/",
])
def test_private_and_odd_addresses_are_refused(url):
    with pytest.raises(webcheck.BlockedAddress):
        webcheck.check_url(url)


def test_check_site_reads_public_pages_respects_robots(site):
    out = webcheck.check_site(site + "/", max_pages=4, allow_private=True)
    urls = [p["url"] for p in out["pages"]]
    assert urls == [site + "/", site + "/about", site + "/shop"]                 # same site only, interesting pages
    assert out["blocked_by_robots"] == [site + "/private/contact"]
    assert "/private/contact" not in [h[0] for h in Site.hits]                    # never requested
    assert all(ua == webcheck.USER_AGENT for _, ua in Site.hits)
    assert out["platform"] == ["woocommerce", "wordpress"] and out["has_whatsapp_link"] and out["social"] == ["facebook.com"]
    assert out["mobile_viewport"] is False and out["https"] is False
    home = out["pages"][0]
    assert home["title"] == "متجر العسل الطبيعي" and home["lang"] == "ar" and home["description"].startswith("عسل سدر")
    assert "الدفع عند الاستلام" in home["text"] and "do not read scripts" not in home["text"]
    one = webcheck.check_site(site + "/", max_pages=1, allow_private=True)
    assert len(one["pages"]) == 1


def test_redirects_are_checked_again_and_html_only(site, monkeypatch):
    # let only the local test site through; the redirect target (10.0.0.1) must still be refused
    monkeypatch.setattr(webcheck, "_public_ip", lambda ip, allow: ip == "127.0.0.1")
    with pytest.raises(webcheck.BlockedAddress):
        webcheck.fetch(site + "/redirect-private", allow_private=True)
    _, status, body, ctype = webcheck.fetch(site + "/logo.png", allow_private=True)
    assert status == 200 and body == b"" and ctype == "image/png"                 # not HTML → not read
    out = webcheck.check_site("http://10.9.9.9/")
    assert out["pages"] == [] and "private" in out["errors"][0]["error"]


# ---------- the employee ----------

@pytest.fixture(scope="module")
def url():
    with temp_database("test_sr") as u:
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
        yield s
    eng.dispose()


def client(url, base, private=True):
    s = Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY, ai_model="auto",
                 ai_timeout_seconds=5, ai_max_output_tokens=4096, ai_daily_request_limit=500, ai_daily_token_limit=500_000,
                 research_allow_private_hosts=private)
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(autouse=True)
def clean(request):
    if "db" not in request.fixturenames:
        yield
        return
    db = request.getfixturevalue("db")
    for m in (AgentMemory, AgentTask, AIRun, ApprovalRequest, Notification, LeadActivity, Lead):
        db.execute(delete(m))
    db.execute(update(Agent).where(Agent.key.in_(("sales-researcher", "sales-manager"))).values(status="active"))
    db.execute(update(Agent).where(Agent.key == "sales-researcher").values(
        tools=SR_TOOLS, permissions=["company.read", "drafts.create", "research.public"], memory_config={"enabled": True, "recent_reports": 3}))
    db.commit()
    yield


def lead(db, website):
    x = Lead(name="متجر العسل", email="owner@honey.example", phone="+201005556667", contact_name="Hany", stage="new", website=website)
    db.add(x)
    db.commit()
    db.refresh(x)
    return x


def test_lead_research(url, model, site, db):
    x = lead(db, site + "/")
    t = client(url, model).post(f"{SR}/tasks", json={"kind": "lead_research", "lead_id": str(x.id)}, headers=ORIGIN).json()
    assert t["status"] == "succeeded", t
    assert {k["key"] for k in t["tools"]} == {"lead.detail", "website.check"}
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "شركة عائلية من 2015" in prompt and "the lead متجر العسل" in prompt
    for secret in ("owner@honey.example", "+201005556667", "Hany", "should never be read", "do not read scripts"):
        assert secret not in prompt
    rep, c = t["report"], t["checks"]
    assert rep["qualification"]["fit"]["level"] == "strong" and rep["qualification"]["decision_maker"]["level"] == "unknown"
    assert c["score"] == 70                                  # fit 30 + need 30 + budget 10 (some) — computed, not written by the model
    assert c["unknown_sources"] == ["https://invented.example/riyadh"] and c["pages_read"] == 3 and c["unsourced"] >= 2
    assert [o["service"] for o in rep["opportunities"]] == ["بوابة دفع إلكتروني", "تحسين سرعة الموقع"]
    assert t["approval_requests"] == [] and c["dropped_actions"][0]["reason"] == "not_permitted"   # never contacts anyone

    # Laila builds on it: her lead record now carries Omar's latest research (short), not the pages again
    Model.seen.clear()
    s = client(url, model).post("/api/v1/agents/sales-manager/tasks", json={"kind": "lead_strategy", "lead_id": str(x.id)}, headers=ORIGIN).json()
    assert s["status"] == "succeeded"
    detail = next(k for k in s["tools"] if k["key"] == "lead.detail")["data"]
    assert detail["latest_research"]["task"] == t["code"] and detail["latest_research"]["score"] == 70
    assert "بوابة دفع إلكتروني" in detail["latest_research"]["opportunities"]
    assert "عسل سدر 1 كيلو" not in Model.seen[-1]["messages"][-1]["content"]          # no web pages in Laila's prompt


def test_lead_without_website_or_private_website(url, model, db, site):
    x = lead(db, None)
    t = client(url, model).post(f"{SR}/tasks", json={"kind": "lead_research", "lead_id": str(x.id)}, headers=ORIGIN).json()
    web = next(k for k in t["tools"] if k["key"] == "website.check")["data"]
    assert t["status"] == "succeeded" and web["site"] is None
    # the real setting: a lead whose "website" points inside the network is never read
    y = lead(db, site + "/")
    t = client(url, model, private=False).post(f"{SR}/tasks", json={"kind": "lead_research", "lead_id": str(y.id)}, headers=ORIGIN).json()
    web = next(k for k in t["tools"] if k["key"] == "website.check")["data"]
    assert web["pages"] == [] and web["errors"] and not Site.hits


def test_rules_and_question(url, model, db, site):
    x = lead(db, site + "/")
    c = client(url, model)
    assert c.post(f"{SR}/tasks", json={"kind": "lead_research"}, headers=ORIGIN).json()["detail"]["code"] == "lead_required"
    assert c.post(f"{SR}/tasks", json={"kind": "pipeline_review"}, headers=ORIGIN).json()["detail"]["code"] == "kind_not_supported"
    assert not Model.seen
    q = c.post(f"{SR}/tasks", json={"kind": "question", "question": "مين محتاج دفع إلكتروني؟"}, headers=ORIGIN).json()
    assert q["status"] == "succeeded" and [k["key"] for k in q["tools"]] == ["leads.pipeline"] and not Site.hits   # no web reading
    # without the research permission the website tool is not run at all
    db.execute(update(Agent).where(Agent.key == "sales-researcher").values(permissions=["company.read", "drafts.create"]))
    db.commit()
    t = c.post(f"{SR}/tasks", json={"kind": "lead_research", "lead_id": str(x.id)}, headers=ORIGIN).json()
    web = next(k for k in t["tools"] if k["key"] == "website.check")
    assert web["ok"] is False and web["error"] == "not_permitted" and "data" not in web and not Site.hits
    assert db.scalar(select(AgentTask).where(AgentTask.id == uuid.UUID(t["id"]))).lead_id == x.id


# ---------- restoring the defaults of employees edited before their migration ----------

def test_agents_defaults_command(url, capsys):
    from app.cli import agents_defaults
    from app.models import AuditLog

    eng = create_engine(url)
    try:
        with Session(eng) as db:
            # like a CEO who activated Omar and cleared his tools before 0016 ran: the migration left him alone
            db.execute(update(Agent).where(Agent.key == "sales-researcher").values(status="active", tools=[], permissions=["company.read", "email.send"]))
            db.commit()
            assert agents_defaults(db, apply=False) == 3
            out = capsys.readouterr().out
            assert "sales-researcher       DIFFERS (status: active)" in out
            assert "tools missing: leads.pipeline, lead.detail, website.check" in out
            assert "permissions missing: drafts.create, research.public" in out and "permissions extra: email.send" in out
            assert "executive-assistant    OK" in out
            db.expire_all()
            assert db.scalar(select(Agent).where(Agent.key == "sales-researcher")).tools == []        # check only: nothing changed
            assert agents_defaults(db, apply=True) == 0
            db.expire_all()
            a = db.scalar(select(Agent).where(Agent.key == "sales-researcher"))
            assert a.tools == SR_TOOLS and a.permissions == ["company.read", "drafts.create", "research.public"] and a.status == "active"
            e = db.scalar(select(AuditLog).where(AuditLog.action == "agent.defaults_restored"))
            assert e.actor_type == "system" and e.details["key"] == "sales-researcher"
            capsys.readouterr()
            assert agents_defaults(db, apply=False) == 0
            assert "DIFFERS" not in capsys.readouterr().out
    finally:
        eng.dispose()


def test_restore_defaults_from_the_page(url, model):
    from app.models import AuditLog

    c = client(url, model)
    a = "/api/v1/agents/sales-researcher"
    assert c.patch(a, json={"tools": ["leads.pipeline"], "permissions": ["company.read"]}, headers=ORIGIN).status_code == 200
    d = c.get(f"{a}/defaults").json()
    assert d["has_defaults"] and not d["matches"]
    assert d["tools_missing"] == ["lead.detail", "website.check"] and d["permissions_missing"] == ["drafts.create", "research.public"]
    assert d["defaults"]["tools"] == SR_TOOLS
    status = c.get(a).json()["status"]
    r = c.post(f"{a}/restore-defaults", headers=ORIGIN)
    assert r.status_code == 200 and r.json()["tools"] == SR_TOOLS and r.json()["status"] == status   # status kept
    assert c.get(f"{a}/defaults").json()["matches"] is True
    assert c.post(f"{a}/restore-defaults", headers=ORIGIN).status_code == 200                       # nothing to do: fine
    eng = create_engine(url)
    try:
        with Session(eng) as db:
            logs = list(db.scalars(select(AuditLog).where(AuditLog.action == "agent.defaults_restored", AuditLog.actor_type == "user")))
            assert len(logs) == 1 and "tools missing: lead.detail, website.check" in logs[0].details["changes"]
    finally:
        eng.dispose()
    # an employee the CEO created has no defaults
    new = c.post("/api/v1/agents", json={"name": "Test Bot", "job_title": "Helper", "department_key": "sales"}, headers=ORIGIN)
    assert new.status_code == 201, new.text
    key = new.json()["key"]
    assert c.get(f"/api/v1/agents/{key}/defaults").json() == {"has_defaults": False}
    assert c.post(f"/api/v1/agents/{key}/restore-defaults", headers=ORIGIN).json()["detail"]["code"] == "no_defaults"
    assert c.delete(f"/api/v1/agents/{key}", headers=ORIGIN).status_code == 204


def test_numbered_steps_in_one_string_are_split():
    from app.ai.runtime import ProjectHealth, ResearchReport, SalesReport, _lines

    one = "1. اتصل بالعميل. 2. اطرح أسئلة عن الحجز. 3. قيّم مع حزمة PrimeBitWeb. 4. ابعت عرض. 5. تابع خلال 48 ساعة."
    assert SalesReport.model_validate({"summary": "s", "strategy": [one]}).strategy == [
        "اتصل بالعميل.", "اطرح أسئلة عن الحجز.", "قيّم مع حزمة PrimeBitWeb.", "ابعت عرض.", "تابع خلال 48 ساعة."]
    assert ResearchReport.model_validate({"summary": "s", "questions": "1) مين صاحب القرار؟ 2) إمتى عايزين تبدأوا؟"}).questions == [
        "مين صاحب القرار؟", "إمتى عايزين تبدأوا؟"]
    assert ProjectHealth.model_validate({"name": "x", "next_steps": ["1. a", "2. b"]}).next_steps == ["a", "b"]
    # years, prices and a lone number never split a sentence
    assert _lines(["تأسست عام 2010. 2 فرع في جدة", "السعر 45,000 جنيه", "3. خطوة"], 10, 500) == [
        "تأسست عام 2010. 2 فرع في جدة", "السعر 45,000 جنيه", "خطوة"]
