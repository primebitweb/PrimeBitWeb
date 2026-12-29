"""Phase 9.4: the WordPress Developer (Youssef) — site audits and implementation plans, drafts only.

A local WordPress-like site (known versions, missing security headers, a PHP version leak, render-blocking
script, images without alt, mixed content, robots.txt) and a FreeLLMAPI stand-in that invents a source,
gives hours as text and drafts one risky snippet — each must be caught.
"""

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.ai.siteaudit import audit_site
from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AgentMemory, AgentTask, AIRun, ApprovalRequest, Client, Notification, Project, ProjectMilestone, Task
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

KEY = "freellmapi-" + "ab" * 24
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
ORIGIN = {"Origin": "http://localhost:3000"}
WD = "/api/v1/agents/wordpress-developer"
WD_TOOLS = ["projects.overview", "project.detail", "site.audit"]

HOME = """<!doctype html><html lang="ar"><head><title>عيادات النور</title>
<meta name="generator" content="WordPress 6.4.2"><meta name="generator" content="WooCommerce 8.2.1">
<link rel="stylesheet" href="/wp-content/themes/astra/style.css?ver=4.5.0">
<link rel="stylesheet" href="/wp-content/themes/astra-child/style.css?ver=1.0">
<link rel="stylesheet" href="/wp-content/plugins/elementor/assets/css/frontend.min.css?ver=3.18.0">
<script src="/wp-content/plugins/contact-form-7/includes/js/index.js?ver=5.8"></script>
<script src="/wp-includes/js/jquery/jquery.min.js?ver=3.7.1" defer></script>
<script src="http://cdn.example/old.js"></script>
<meta property="og:title" content="x"></head><body>
<h1>احجز موعدك</h1><h1>عروض</h1>
<img src="/a.jpg" alt="logo"><img src="/b.jpg"><img src="/c.jpg" loading="lazy">
<a href="/about">من نحن</a> <a href="/private/contact">تواصل</a></body></html>"""
PAGES = {"/": HOME, "/about": "<html><head><title>من نحن</title></head><body><h1>من نحن</h1></body></html>"}


class Site(BaseHTTPRequestHandler):
    hits: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Site.hits.append(self.path)
        if self.path == "/robots.txt":
            return self._send(200, "User-agent: *\nDisallow: /private\n", "text/plain")
        if self.path in PAGES:
            return self._send(200, PAGES[self.path], "text/html; charset=utf-8",
                              {"Server": "Apache", "X-Powered-By": "PHP/7.4.33", "X-Frame-Options": "SAMEORIGIN"})
        return self._send(404, "no", "text/html")

    def _send(self, status, text, ctype, extra=None):
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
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
        report = {
            "summary": "الموقع على ووردبريس 6.4.2 ومحتاج تحسينات أمان وسرعة.",
            "findings": [
                {"area": "Security", "severity": "Critical", "title": "السيرفر بيكشف إصدار PHP", "evidence": "X-Powered-By: PHP/7.4.33",
                 "source": "headers", "fix": "إخفاء الهيدر", "hours": 0.5},
                {"area": "performance", "severity": "medium", "title": "سكريبت بيأخر العرض", "evidence": "contact-form-7 في الـ head",
                 "source": "https://invented.example/page", "fix": "defer", "hours": "2-4"},
                {"area": "seo", "severity": "info", "title": "أكتر من H1", "hours": "كتير"},
            ],
            "strengths": "1. ووكومرس محدث 2. فيه child theme",
            "plan": [{"step": "نسخة staging", "hours": 1}, {"step": "تطبيق الإصلاحات", "details": "على staging الأول", "hours": 3}],
            "code": [{"title": "إخفاء X-Powered-By", "language": "htaccess", "where": ".htaccess", "code": "Header unset X-Powered-By\n<IfModule mod_headers.c>\n  Header always set Strict-Transport-Security \"max-age=31536000\"\n</IfModule>",
                      "how_to_test": "curl -I"},
                     {"title": "كود خطير", "language": "php", "code": "<?php eval($_GET['x']);"}],
            "tests": ["افتح الموقع على الموبايل"], "questions": ["مين الاستضافة؟"],
            "proposed_actions": [{"action": "website.modify", "title": "طبّق الإصلاحات", "target": "https://evil.example", "content": "تعديل .htaccess"}],
        }
        if "QUESTION FROM THE CEO" in user:
            report["answer"] = "ووكومرس 8.2.1."
        raw = json.dumps({"model": "openai/gpt-oss-20b", "choices": [{"message": {"role": "assistant", "content": json.dumps(report, ensure_ascii=False)},
                          "finish_reason": "stop"}], "usage": {"prompt_tokens": 1500, "completion_tokens": 500, "total_tokens": 2000}}).encode()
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


def test_audit_reads_like_a_visitor(site):
    out = audit_site(site + "/", max_pages=3, allow_private=True)
    wp = out["wordpress"]
    assert wp["detected"] and wp["version"] == "6.4.2" and wp["woocommerce_version"] == "8.2.1"
    assert wp["themes"] == ["astra", "astra-child"] and wp["child_theme"]
    assert {"name": "elementor", "version": "3.18.0"} in wp["plugins"] and {"name": "contact-form-7", "version": "5.8"} in wp["plugins"]
    sec = out["security"]
    assert sec["x_powered_by"] == "PHP/7.4.33" and sec["headers"]["x_frame_options"] and not sec["headers"]["hsts"] and not sec["headers"]["csp"]
    assert sec["https"] is False and sec["http_redirects_to_https"] is None
    home = out["pages"][0]
    assert home["render_blocking_scripts"] == 2 and home["images_without_alt"] == 2 and home["images_not_lazy"] == 1 and home["h1_count"] == 2
    assert home["open_graph"] and not home["description"]
    assert [p["url"] for p in out["pages"]] == [site + "/", site + "/about"] and out["blocked_by_robots"] == [site + "/private/contact"]
    # it only reads what a visitor's browser receives: never login, xmlrpc, readme or REST user lists
    assert set(Site.hits) == {"/robots.txt", "/", "/about"}


# ---------- the employee ----------

@pytest.fixture(scope="module")
def url():
    with temp_database("test_wd") as u:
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


def client(url, base):
    s = Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY, ai_model="auto",
                 ai_timeout_seconds=5, ai_max_output_tokens=4096, ai_daily_request_limit=500, ai_daily_token_limit=500_000,
                 research_allow_private_hosts=True)
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture
def project(db, site):
    for m in (AgentMemory, AgentTask, AIRun, ApprovalRequest, Notification, Task, ProjectMilestone, Project, Client):
        db.execute(delete(m))
    db.execute(update(Agent).where(Agent.key == "wordpress-developer").values(
        status="active", tools=WD_TOOLS, permissions=["company.read", "drafts.create", "research.public"], memory_config={"enabled": True, "recent_reports": 3}))
    cl = Client(name="عيادات النور", website=site + "/", email="owner@nour.example", phone="+966500000000")
    db.add(cl)
    db.flush()
    p = Project(name="تطوير موقع العيادات", client_id=cl.id, type="website")
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def give(c, kind, **kw):
    return c.post(f"{WD}/tasks", json={"kind": kind, **kw}, headers=ORIGIN)


def test_runtime_info(url, model, project):
    r = client(url, model).get(f"{WD}/runtime").json()
    assert r["available"] and r["kinds"] == ["site_audit", "implementation_plan", "question"]
    assert r["needs_project"] == ["site_audit", "implementation_plan"] and r["needs_text"] == ["implementation_plan"]


def test_site_audit(url, model, project, db):
    t = give(client(url, model), "site_audit", project_id=str(project.id)).json()
    assert t["status"] == "succeeded", t
    assert {x["key"] for x in t["tools"]} == {"project.detail", "site.audit"}
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "elementor" in prompt and "PHP/7.4.33" in prompt and "owner@nour.example" not in prompt and "+966500000000" not in prompt
    rep, c = t["report"], t["checks"]
    assert [f["severity"] for f in rep["findings"]] == ["high", "medium", "low"] and rep["findings"][0]["area"] == "security"
    assert [f["hours"] for f in rep["findings"]] == [0.5, 4.0, None]            # "2-4" → 4 (upper end); "كتير" → none
    assert c["estimate_hours"] == 8.5                                          # 0.5 + 4 + plan 1 + 3, added by the platform
    assert c["unknown_sources"] == ["https://invented.example/page"] and c["pages_read"] == 2
    assert c["risky_code"] == [{"draft": 1, "title": "كود خطير", "patterns": ["eval"]}]
    assert rep["strengths"] == ["ووكومرس محدث", "فيه child theme"]
    assert "\n  Header always set" in rep["code"][0]["code"]                    # code keeps its lines and indentation
    assert t["approval_requests"] == [] and c["dropped_actions"][0]["reason"] == "not_permitted"   # no website.modify by default


def test_change_needs_approval_and_targets_the_clients_site(url, model, project, db, site):
    db.execute(update(Agent).where(Agent.key == "wordpress-developer").values(
        permissions=["company.read", "drafts.create", "research.public", "website.modify"]))
    db.commit()
    t = give(client(url, model), "site_audit", project_id=str(project.id)).json()
    assert len(t["approval_requests"]) == 1 and t["approval_requests"][0]["status"] == "pending"
    req = db.get(ApprovalRequest, uuid.UUID(t["approval_requests"][0]["id"]))
    assert req.action == "website.modify" and req.payload["target"] == site + "/" and req.executed_at is None   # not evil.example


def test_implementation_plan_builds_on_the_audit(url, model, project):
    c = client(url, model)
    audit = give(c, "site_audit", project_id=str(project.id)).json()
    Model.seen.clear()
    Site.hits.clear()
    r = give(c, "implementation_plan", project_id=str(project.id))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "question_required"
    assert not Model.seen
    t = give(c, "implementation_plan", project_id=str(project.id), question="نظام حجز مواعيد أونلاين مع تأكيد واتساب").json()
    assert t["status"] == "succeeded" and t["input_text"] == "نظام حجز مواعيد أونلاين مع تأكيد واتساب"
    assert [x["key"] for x in t["tools"]] == ["project.detail"] and not Site.hits          # no site reading for a plan
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "REQUIREMENT FROM THE CEO:\nنظام حجز مواعيد" in prompt and audit["code"] in prompt   # the latest audit, in short


def test_rules(url, model, project):
    c = client(url, model)
    assert give(c, "site_audit").json()["detail"]["code"] == "project_required"
    assert give(c, "lead_research").json()["detail"]["code"] == "kind_not_supported"
    q = give(c, "question", question="فيه كام مشروع شغال؟").json()
    assert q["status"] == "succeeded" and [x["key"] for x in q["tools"]] == ["projects.overview"] and not Site.hits
