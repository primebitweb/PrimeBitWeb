"""Phase 9.2: the Sales Manager (Laila) — pipeline reviews, lead strategies and drafts.

A local HTTP server answers like FreeLLMAPI and records what it was sent. It deliberately invents a
lead, a price and an e-mail address, so the tests show each of them is caught.
"""

import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import (
    Agent,
    AgentMemory,
    AgentTask,
    AIRun,
    ApprovalRequest,
    Lead,
    LeadActivity,
    Notification,
    User,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
)
from app.workflows.worker import tick
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

KEY = "freellmapi-" + "ab" * 24
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
SM = "/api/v1/agents/sales-manager"
SM_TOOLS = ["leads.overview", "leads.pipeline", "lead.detail", "services.catalog"]


class Model(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Model.seen.append(body)
        user = body["messages"][-1]["content"]
        report = {"summary": "فيه متابعة متأخرة وعميل قريب من القفل.", "risks": [], "missing_data": []}
        if "sales strategy" in user:
            report.update({
                "leads": [{"name": "متجر التمر", "stage": "qualified", "next_step": "ابعت العرض", "when": "2027-01-05", "risk": "LOW"}],
                "strategy": ["اعرض باقة المتجر", "حدد اجتماع"],
                "drafts": [{"type": "Proposal", "title": "عرض متجر ووكومرس", "content": "السعر 45,000 جنيه شامل التصميم، والاستضافة 12,500 جنيه في السنة."},
                           "أهلاً، حابين نكمل معاكم؟"],                       # a plain string draft
                "proposed_actions": [{"action": "email.send", "title": "ابعت العرض", "target": "fake@evil.example", "content": "السعر 45,000 جنيه."}],
            })
        else:
            report.update({
                "leads": [{"name": "متجر التمر", "next_step": "ابعت العرض", "risk": "high"},
                          {"name": "شركة وهمية", "next_step": "اتصل"}],
                "follow_ups": [{"name": "متجر التمر", "next_step": "ابعت العرض", "when": "2026-12-28"}],
                "insights": ["مكسبناش ولا عميل الشهر ده"],
                "proposed_actions": [{"action": "email.send", "title": "متابعة", "target": "x@y.example", "content": "أهلاً"}],
            })
            if "QUESTION FROM THE CEO" in user:
                report["answer"] = "أقرب عميل للقفل متجر التمر."
        text = json.dumps(report, ensure_ascii=False)
        raw = json.dumps({"model": "openai/gpt-oss-20b", "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 600, "completion_tokens": 300, "total_tokens": 900}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture(scope="module")
def model():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_sm") as u:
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


def settings(url, base):
    return Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY, ai_model="auto",
                    ai_timeout_seconds=5, ai_max_output_tokens=4096, ai_daily_request_limit=500, ai_daily_token_limit=500_000)


def client(url, base, who=CEO):
    c = TestClient(create_app(settings(url, base)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(autouse=True)
def clean(db):
    for m in (WorkflowRunStep, WorkflowRun, AgentMemory, AgentTask, AIRun, ApprovalRequest, Notification, LeadActivity, Lead):
        db.execute(delete(m))
    db.execute(update(Agent).where(Agent.key == "sales-manager").values(
        status="active", tools=SM_TOOLS, permissions=["company.read", "drafts.create"], memory_config={"enabled": True, "recent_reports": 3}))
    db.commit()
    Model.seen.clear()


def seed(db):
    ceo = db.scalar(select(User).where(User.email == CEO[0]))
    now = datetime.now(timezone.utc)
    a = Lead(name="متجر التمر", contact_name="Khaled Owner", email="owner@tamr.example", phone="+201001234567", stage="qualified",
             service="WooCommerce store", estimated_value=45000, currency="EGP", owner_user_id=ceo.id, country="Egypt",
             next_follow_up_at=now - timedelta(days=2), next_follow_up_note="ابعت العرض")
    b = Lead(name="عيادة النور", email="clinic@nour.example", stage="new", service="Clinic site")
    db.add_all([a, b, Lead(name="Lost Co", stage="lost", lost_reason="السعر عالي")])
    db.flush()
    db.add(LeadActivity(lead_id=a.id, kind="call", body="العميل عايز متجر بالعربي والإنجليزي", occurred_at=now - timedelta(days=5), created_by_user_id=ceo.id))
    db.commit()
    db.refresh(a)
    db.refresh(b)
    return a, b


def give(c, kind, **kw):
    return c.post(f"{SM}/tasks", json={"kind": kind, **kw}, headers=ORIGIN)


def test_runtime_info(url, model):
    r = client(url, model).get(f"{SM}/runtime").json()
    assert r["available"] and r["kinds"] == ["pipeline_review", "lead_strategy", "question"]
    assert r["lead_kinds"] == ["lead_strategy", "question"] and r["needs_lead"] == ["lead_strategy"] and r["project_kinds"] == []
    assert {t["key"] for t in r["tools"] if t["assigned"] and t["permitted"]} == set(SM_TOOLS)


def test_pipeline_review(url, model, db):
    a, b = seed(db)
    t = give(client(url, model), "pipeline_review").json()
    assert t["status"] == "succeeded" and t["lead"] is None
    assert {x["key"] for x in t["tools"]} == {"leads.pipeline", "leads.overview"}            # not lead.detail
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "متجر التمر" in prompt and "عيادة النور" in prompt
    for secret in ("owner@tamr.example", "+201001234567", "Khaled Owner", "clinic@nour.example"):
        assert secret not in prompt                                                          # never contact details
    pipe = next(x for x in t["tools"] if x["key"] == "leads.pipeline")["data"]
    tamr = next(x for x in pipe["open_leads"] if x["name"] == "متجر التمر")
    assert tamr["follow_up_overdue_days"] == 2 and tamr["days_since_last_contact"] == 5 and tamr["estimated_value"] == "45000.00"
    assert pipe["open_total"] == 2 and pipe["lost_last_30_days"] == 1 and pipe["lost_reasons_last_30_days"] == ["السعر عالي"]
    rep = t["report"]
    assert rep["leads"][0]["risk"] == "high" and rep["follow_ups"][0]["when"] == "2026-12-28" and rep["insights"]
    assert t["checks"]["unknown_leads"] == ["شركة وهمية"]
    # no chosen lead → no trusted address: a suggested e-mail stays a draft even with the permission
    db.execute(update(Agent).where(Agent.key == "sales-manager").values(permissions=["company.read", "drafts.create", "email.send"]))
    db.commit()
    t2 = give(client(url, model), "pipeline_review").json()
    assert t2["approval_requests"] == [] and t2["checks"]["dropped_actions"][0]["reason"] == "incomplete"


def test_lead_strategy_reads_one_lead_and_checks_prices(url, model, db):
    a, b = seed(db)
    t = give(client(url, model), "lead_strategy", lead_id=str(a.id)).json()
    assert t["status"] == "succeeded" and t["lead"] == {"id": str(a.id), "name": "متجر التمر"}
    assert {x["key"] for x in t["tools"]} == {"lead.detail", "services.catalog"}   # the lead + the price list (10.1)
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "the lead متجر التمر" in prompt and "عيادة النور" not in prompt                 # only this lead
    assert "العميل عايز متجر بالعربي والإنجليزي" in prompt                                  # its history
    assert "owner@tamr.example" not in prompt and "+201001234567" not in prompt and "Khaled Owner" not in prompt
    assert '"has_email":true' in prompt
    rep = t["report"]
    assert [d["type"] for d in rep["drafts"]] == ["proposal", "follow_up"] and rep["strategy"] and rep["leads"][0]["risk"] == "low"
    assert t["checks"]["unverified_amounts"] == [12500]                                    # 45,000 is the lead's value; 12,500 was invented
    assert t["approval_requests"] == [] and t["checks"]["dropped_actions"][0]["reason"] == "not_permitted"   # drafts only by default


def test_approval_target_comes_from_the_lead_not_the_model(url, model, db):
    a, _ = seed(db)
    db.execute(update(Agent).where(Agent.key == "sales-manager").values(permissions=["company.read", "drafts.create", "email.send"]))
    db.commit()
    t = give(client(url, model), "lead_strategy", lead_id=str(a.id)).json()
    assert len(t["approval_requests"]) == 1 and t["approval_requests"][0]["status"] == "pending"
    req = db.get(ApprovalRequest, uuid.UUID(t["approval_requests"][0]["id"]))
    assert req.payload["target"] == "owner@tamr.example"                                   # not fake@evil.example
    assert req.requested_by_agent_id is not None and req.executed_at is None


def test_rules(url, model, db):
    a, _ = seed(db)
    c = client(url, model)
    assert give(c, "lead_strategy").json()["detail"]["code"] == "lead_required"
    assert give(c, "pipeline_review", lead_id=str(a.id)).json()["detail"]["code"] == "lead_not_supported"
    assert give(c, "lead_strategy", lead_id="00000000-0000-0000-0000-000000000000").json()["detail"]["code"] == "invalid_lead"
    assert give(c, "project_review").json()["detail"]["code"] == "kind_not_supported"
    assert c.post("/api/v1/agents/project-manager/tasks", json={"kind": "question", "question": "x", "lead_id": str(a.id)},
                  headers=ORIGIN).json()["detail"]["code"] in ("lead_not_supported", "agent_not_active")
    assert not Model.seen
    q = give(c, "question", question="مين أقرب عميل للقفل؟", lead_id=str(a.id)).json()
    assert q["status"] == "succeeded" and q["report"]["answer"] and {x["key"] for x in q["tools"]} == {"lead.detail", "services.catalog"}
    assert client(url, model, VIEWER).post(f"{SM}/tasks", json={"kind": "pipeline_review"}, headers=ORIGIN).status_code == 403
    # a deleted lead keeps the task
    db.execute(delete(Lead).where(Lead.id == a.id))
    db.commit()
    assert db.scalar(select(func.count()).select_from(AgentTask).where(AgentTask.lead_id.is_(None), AgentTask.kind == "question")) == 1


def test_weekly_sales_review_workflow(url, model, db):
    seed(db)
    c = client(url, model)
    assert c.patch("/api/v1/workflows/sales-review", json={"enabled": True}, headers=ORIGIN).status_code == 200
    r = c.post("/api/v1/workflows/sales-review/run", headers=ORIGIN).json()
    e = create_engine(url)
    try:
        tick(e, settings(url, model))
    finally:
        e.dispose()
    db.expire_all()
    run = db.get(WorkflowRun, uuid.UUID(r["id"]))
    assert run.status == "succeeded", (run.error_code, run.error_message)
    assert len(Model.seen) == 1
    steps = {x.step_key: x for x in db.scalars(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id))}
    assert "متجر التمر: ابعت العرض" in steps["follow_ups"].output["message_ar"]
    wf = db.scalar(select(Workflow).where(Workflow.key == "sales-review"))
    wf.enabled, wf.owner_user_id, wf.enabled_at = False, None, None
    db.commit()


def test_catalog_prices_are_known_prices(url, model, db):
    """10.1: a price taken from the services catalog is not flagged; the catalog is not read for a pipeline review."""
    from app.models import Service, ServicePrice

    a, _ = seed(db)
    svc = Service(name="Hosting yearly", category="hosting", pricing="yearly", prices=[ServicePrice(currency="EGP", amount=12500)])
    db.add(svc)
    db.commit()
    try:
        t = give(client(url, model), "lead_strategy", lead_id=str(a.id)).json()
        cat = next(x for x in t["tools"] if x["key"] == "services.catalog")["data"]
        assert cat["services"][0]["prices"] == {"EGP": "12500.00"} and cat["services"][0]["pricing"] == "yearly"
        assert t["checks"]["unverified_amounts"] == []                    # 45,000 = lead value, 12,500 = catalog price
        p = give(client(url, model), "pipeline_review").json()
        assert "services.catalog" not in {x["key"] for x in p["tools"]}  # not needed to review the pipeline (tokens)
    finally:
        db.delete(svc)
        db.commit()


def test_totals_of_known_prices_are_accepted():
    """A first-payment total made of catalog prices written in the same draft is not flagged; a discount or a made-up total is."""
    from app.ai.runtime import unverified_in

    known = {5500, 350, 45000}
    assert unverified_in("Business 5,500 SAR + Care 350 SAR / month. Total: 5,850 SAR", known) == set()
    assert unverified_in("Business 5,500 SAR, 10% off: 4,950 SAR", known) == {4950}
    assert unverified_in("Total: 5,850 SAR", known) == {5850}            # its parts are not written in the draft
    assert unverified_in("5,500 + 350 + 45,000 = 50,850", known) == set()
    assert unverified_in("Total 6,000 for 5,500 and 350", known) == {6000}
