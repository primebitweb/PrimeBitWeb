"""Phase 8: the workflow engine (LangGraph + PostgreSQL checkpoints).

Runs are driven with tick(), exactly what the background worker does, against the same local
model server as the Executive Assistant tests (it reads what it was sent).
"""

import threading
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from psycopg import connect
from pydantic import ValidationError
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
    AuditLog,
    Notification,
    SystemControl,
    User,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
)
from app.workflows.definitions import condition_met, parse_steps, render
from app.workflows.engine import checkpoint_dsn
from app.workflows.worker import latest_slot, next_slot, tick
from tests.conftest import needs_db, temp_database
from tests.test_executive import EA_PERMS, EA_TOOLS, KEY, Model

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
W = "/api/v1/workflows"


@pytest.fixture(scope="module")
def model():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_workflows") as u:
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


@pytest.fixture
def eng(url):
    e = create_engine(url)
    yield e
    e.dispose()


def settings(url, base, **kw):
    v = dict(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY, ai_model="auto",
             ai_timeout_seconds=5, workflow_worker=False)
    v.update(kw)
    return Settings(**v)


def client(url, base, who=CEO):
    c = TestClient(create_app(settings(url, base)))
    if who:
        assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(autouse=True)
def clean(db):
    for m in (WorkflowRunStep, ApprovalRequest, WorkflowRun, AgentMemory, AgentTask, AIRun, Notification):
        db.execute(delete(m))
    db.execute(update(Workflow).values(enabled=False, enabled_at=None, owner_user_id=None))
    db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None, ai_paused=False, ai_pause_reason=None))
    db.execute(update(Agent).where(Agent.key == "executive-assistant").values(
        status="active", tools=EA_TOOLS, permissions=EA_PERMS, memory_config={"enabled": True, "recent_reports": 3}))
    db.commit()
    Model.mode, Model.proposed = "good", []
    Model.seen.clear()


def go(url, model, n=1):
    e = create_engine(url)
    try:
        for _ in range(n):
            tick(e, settings(url, model))
    finally:
        e.dispose()


def run_of(db, run_id):
    db.expire_all()
    return db.get(WorkflowRun, run_id)


def steps_of(db, run_id):
    db.expire_all()
    return {s.step_key: s for s in db.scalars(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run_id))}


def start(c, key):
    r = c.post(f"{W}/{key}/run", headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- definitions ----------

def test_definitions_are_validated():
    ok = [{"key": "a", "type": "agent_task", "title": {"en": "A", "ar": "أ"}, "agent": "executive-assistant", "kind": "daily_brief"}]
    assert parse_steps(ok, agents={"executive-assistant"})[0].retries == 2
    bad = [
        ok + ok,                                                                                                   # same key twice
        [{**ok[0], "kind": "question"}],                                                                           # question without text
        [{"key": "n", "type": "notify", "title": {"en": "N", "ar": "ن"}, "message": {"en": "{{steps.later.summary}}", "ar": "x"}}],
        [{"key": "s", "type": "announce", "title": {"en": "S", "ar": "ن"}, "approval_step": "nope"}],              # no checkpoint
        [{"key": "p", "type": "approval", "title": {"en": "P", "ar": "م"}, "action": "email.send",
          "request_title": {"en": "x", "ar": "x"}, "content": "x"}],                                              # not a workflow action
        [{**ok[0], "key": "Bad Key"}],
        [{**ok[0], "unknown": 1}],
    ]
    for b in bad:
        with pytest.raises((ValidationError, ValueError)):
            parse_steps(b, agents={"executive-assistant"})
    with pytest.raises(ValueError):
        parse_steps(ok, agents={"sales-manager"})


def test_templates_and_conditions():
    out = {"brief": {"summary": "S", "priorities": [{"title": "Fix", "ref": "TSK-0001"}, {"title": "Call"}], "escalations": []}}
    today = datetime(2026, 12, 28).date()
    assert render("{{workflow}} {{today}}: {{steps.brief.summary}}\n{{steps.brief.priorities}}", out, today=today, workflow="W") == \
        "W 2026-12-28: S\n- Fix (TSK-0001)\n- Call"
    assert render("{{steps.missing.x}}x", out, today=today, workflow="W") == "x"
    assert condition_met(None, out)            # no condition: always runs
    from app.workflows.definitions import When
    assert not condition_met(When(step="brief", field="escalations"), out)
    assert condition_met(When(step="brief", field="priorities", op="gt", value=1), out)


def test_built_ins_are_seeded_off(db):
    rows = {w.key: w for w in db.scalars(select(Workflow))}
    assert set(rows) == {"daily-brief", "weekly-review", "projects-review", "sales-review", "finance-watch", "monthly-invoices", "team-leads-daily", "leads-weekly"}
    assert rows["monthly-invoices"].trigger == "monthly" and rows["monthly-invoices"].trigger_monthday == 1
    assert all(w.built_in and not w.enabled for w in rows.values())
    assert rows["weekly-review"].steps[1]["use_tools"] is False      # the drafting step does not re-read company data


def test_schedule_slots():
    s = Settings(app_env="test", company_timezone="Africa/Cairo")
    wf = Workflow(trigger="daily", trigger_time="08:30")
    at = lambda h, m=0: datetime(2026, 12, 28, h, m, tzinfo=s.company_tz).astimezone(timezone.utc)  # noqa: E731 (Monday)
    assert latest_slot(wf, s, at(7)) == datetime(2026, 12, 27, 8, 30, tzinfo=s.company_tz)
    assert latest_slot(wf, s, at(9)) == datetime(2026, 12, 28, 8, 30, tzinfo=s.company_tz)
    assert next_slot(wf, s, at(9)) == datetime(2026, 12, 29, 8, 30, tzinfo=s.company_tz)
    wk = Workflow(trigger="weekly", trigger_time="09:00", trigger_weekday=6)  # Sunday
    assert latest_slot(wk, s, at(10)) == datetime(2026, 12, 27, 9, 0, tzinfo=s.company_tz)
    assert latest_slot(Workflow(trigger="manual"), s, at(10)) is None
    # Phase 11.1: monthly, on a day 1-28
    mo = Workflow(trigger="monthly", trigger_time="09:30", trigger_monthday=1)
    assert latest_slot(mo, s, at(10)) == datetime(2026, 12, 1, 9, 30, tzinfo=s.company_tz)
    assert next_slot(mo, s, at(10)) == datetime(2027, 1, 1, 9, 30, tzinfo=s.company_tz)
    jan1 = datetime(2027, 1, 1, 9, 0, tzinfo=s.company_tz)
    assert latest_slot(mo, s, jan1) == datetime(2026, 12, 1, 9, 30, tzinfo=s.company_tz)      # 30 minutes before: still December's
    assert latest_slot(mo, s, jan1 + timedelta(minutes=31)) == datetime(2027, 1, 1, 9, 30, tzinfo=s.company_tz)
    mo28 = Workflow(trigger="monthly", trigger_time="08:00", trigger_monthday=28)
    assert latest_slot(mo28, s, datetime(2027, 3, 1, 7, 0, tzinfo=s.company_tz)) == datetime(2027, 2, 28, 8, 0, tzinfo=s.company_tz)
    assert next_slot(mo28, s, datetime(2027, 3, 1, 7, 0, tzinfo=s.company_tz)) == datetime(2027, 3, 28, 8, 0, tzinfo=s.company_tz)


# ---------- runs ----------

def test_daily_brief_run(url, model, db):
    c = client(url, model)
    r = start(c, "daily-brief")
    assert r["status"] == "queued" and r["code"].startswith("WFR-") and [s["status"] for s in r["steps"]] == ["pending"] * 3
    go(url, model)
    run = run_of(db, r["id"])
    assert run.status == "succeeded" and run.started_at and run.finished_at
    st = steps_of(db, r["id"])
    assert [st[k].status for k in ("brief", "tell_ceo", "decisions")] == ["succeeded"] * 3      # the brief has an escalation
    assert st["brief"].output["task_code"].startswith("AGT-") and st["brief"].attempts == 1
    task = db.get(AgentTask, st["brief"].agent_task_id)
    ceo = db.scalar(select(User).where(User.email == CEO[0]))
    assert task.requested_by_user_id == ceo.id and task.status == "succeeded"
    notes = db.scalars(select(Notification).where(Notification.user_id == ceo.id, Notification.type == "workflow.notice")).all()
    assert len(notes) == 2 and any("ملخص النهارده جاهز" in n.params["message_ar"] for n in notes)
    assert any("قرار محتاجك" in n.params["message_ar"] for n in notes)
    # LangGraph kept the run's progress in its own tables
    with connect(checkpoint_dsn(url)) as conn:
        assert conn.execute("SELECT count(*) FROM checkpoints WHERE thread_id = %s", (r["id"],)).fetchone()[0] > 0
    d = c.get(f"{W}/runs/{r['id']}").json()
    assert d["status"] == "succeeded" and d["steps"][0]["agent_task"]["code"] == task.code
    db.expire_all()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "workflow.run_started")).details["workflow"] == "daily-brief"


def test_weekly_review_waits_for_approval_then_shares(url, model, db):
    c = client(url, model)
    r = start(c, "weekly-review")
    go(url, model)
    run = run_of(db, r["id"])
    assert run.status == "waiting_approval" and run.current_step == "approve"
    st = steps_of(db, r["id"])
    assert st["report"].status == "succeeded" and st["plan"].status == "succeeded" and st["approve"].status == "waiting"
    # the drafting step did not read company data again (tokens): no tools, empty DATA
    plan_task = db.get(AgentTask, st["plan"].agent_task_id)
    assert plan_task.tools == [] and "DATA:\n{}" in Model.seen[-1]["messages"][-1]["content"]
    assert "Report summary: يوم مزدحم" in Model.seen[-1]["messages"][-1]["content"]           # it builds on the report
    req = db.get(ApprovalRequest, st["approve"].approval_id)
    assert req.status == "pending" and req.action == "team.announce" and req.risk == "low" and req.workflow_run_id == run.id
    assert req.requested_by_user_id is None and req.requested_by_agent_id is None
    assert req.payload == {"target": "team", "content": "عندك مهمة متأخرة واحدة."}
    n = db.scalar(select(Notification).where(Notification.type == "approval.requested"))
    assert n.params["by_workflow"] is True and n.params["by"] == "Weekly review and team priorities"
    calls = len(Model.seen)
    go(url, model)                                                     # nothing decided yet: still waiting, no tokens
    assert run_of(db, r["id"]).status == "waiting_approval" and len(Model.seen) == calls
    a = c.get(f"/api/v1/approvals/{req.id}").json()
    assert a["requested_by_workflow"]["code"] == run.code
    assert c.post(f"/api/v1/approvals/{req.id}/approve", json={}, headers=ORIGIN).status_code == 200
    go(url, model)
    run = run_of(db, r["id"])
    st = steps_of(db, r["id"])
    assert run.status == "succeeded" and st["approve"].status == "succeeded" and st["approve"].attempts == 1   # resumed, not redone
    assert st["share"].status == "succeeded" and len(Model.seen) == calls                     # no model call after the approval
    db.expire_all()
    assert db.get(ApprovalRequest, req.id).status == "executed"                               # used through the guard
    ann = db.scalars(select(Notification).where(Notification.type == "team.announcement")).all()
    assert len(ann) == 2 and all(x.params["content"] == "عندك مهمة متأخرة واحدة." for x in ann)   # CEO and viewer
    assert db.scalar(select(func.count()).select_from(AgentTask)) == 2                         # report + plan, nothing repeated


def test_rejected_approval_stops_the_run(url, model, db):
    c = client(url, model)
    r = start(c, "weekly-review")
    go(url, model)
    req_id = steps_of(db, r["id"])["approve"].approval_id
    c.post(f"/api/v1/approvals/{req_id}/reject", json={"note": "Not this week"}, headers=ORIGIN)
    go(url, model)
    run = run_of(db, r["id"])
    st = steps_of(db, r["id"])
    assert run.status == "rejected" and run.error_code == "approval_rejected" and st["approve"].status == "failed"
    assert "share" not in st and db.scalar(select(Notification).where(Notification.type == "team.announcement")) is None


def test_temporary_failures_are_retried_later(url, model, db):
    c = client(url, model)
    Model.mode = "down"
    r = start(c, "daily-brief")
    go(url, model)
    run = run_of(db, r["id"])
    assert run.status == "waiting_retry" and run.error_code == "ai_provider_error"
    assert 50 <= (run.next_attempt_at - datetime.now(timezone.utc)).total_seconds() <= 61
    go(url, model)
    assert run_of(db, r["id"]).status == "waiting_retry"                       # not yet: waits for its time
    Model.mode = "good"
    db.execute(update(WorkflowRun).where(WorkflowRun.id == run.id).values(next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    db.commit()
    go(url, model)
    st = steps_of(db, r["id"])
    assert run_of(db, r["id"]).status == "succeeded" and st["brief"].attempts == 2 and len(st["brief"].errors) == 1


def test_retries_run_out_then_the_owner_is_told(url, model, db):
    c = client(url, model)
    Model.mode = "down"
    r = start(c, "daily-brief")
    for _ in range(3):
        go(url, model)
        db.execute(update(WorkflowRun).where(WorkflowRun.id == r["id"], WorkflowRun.status == "waiting_retry")
                   .values(next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        db.commit()
    run = run_of(db, r["id"])
    assert run.status == "failed" and steps_of(db, r["id"])["brief"].attempts == 3
    assert db.scalar(select(Notification).where(Notification.type == "workflow.failed")).params["error"] == "ai_provider_error"
    # manual retry continues from the failed step
    Model.mode = "good"
    assert c.post(f"{W}/runs/{r['id']}/retry", headers=ORIGIN).json()["status"] == "queued"
    go(url, model)
    assert run_of(db, r["id"]).status == "succeeded"


def test_wrong_answers_are_not_retried(url, model, db):
    """complete() already asked once to fix the format; retrying would spend tokens on the same mistake."""
    c = client(url, model)
    Model.mode = "garbage"
    r = start(c, "daily-brief")
    go(url, model)
    run = run_of(db, r["id"])
    assert run.status == "failed" and run.error_code == "ai_invalid_output" and steps_of(db, r["id"])["brief"].attempts == 1
    assert len(Model.seen) == 2                                                  # the answer and one correction, nothing more


def test_one_run_at_a_time_and_cancel(url, model, db):
    c = client(url, model)
    r = start(c, "weekly-review")
    assert c.post(f"{W}/weekly-review/run", headers=ORIGIN).json()["detail"]["code"] == "workflow_already_running"
    go(url, model)
    req_id = steps_of(db, r["id"])["approve"].approval_id
    d = c.post(f"{W}/runs/{r['id']}/cancel", headers=ORIGIN).json()
    assert d["status"] == "cancelled"
    db.expire_all()
    assert db.get(ApprovalRequest, req_id).status == "cancelled"                # its pending approval is withdrawn too
    assert c.post(f"{W}/runs/{r['id']}/cancel", headers=ORIGIN).json()["detail"]["code"] == "run_finished"
    assert c.post(f"{W}/runs/{r['id']}/retry", headers=ORIGIN).json()["detail"]["code"] == "run_not_failed"


def test_emergency_stop_holds_everything(url, model, db):
    c = client(url, model)
    r = start(c, "daily-brief")
    db.execute(update(SystemControl).values(emergency_stop=True, emergency_reason="test"))
    db.commit()
    go(url, model)
    assert run_of(db, r["id"]).status == "queued" and Model.seen == []
    db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None))
    db.commit()
    go(url, model)
    assert run_of(db, r["id"]).status == "succeeded"


def test_owner_without_permission_fails_clearly(url, model, db):
    c = client(url, model)
    r = start(c, "daily-brief")
    viewer = db.scalar(select(User).where(User.email == VIEWER[0]))
    db.execute(update(WorkflowRun).where(WorkflowRun.id == r["id"]).values(requested_by_user_id=viewer.id))
    db.commit()
    go(url, model)
    run = run_of(db, r["id"])
    assert run.status == "failed" and run.error_code == "owner_not_permitted" and Model.seen == []


def test_schedule_creates_one_run_per_slot(url, model, db):
    c = client(url, model)
    assert c.patch(f"{W}/daily-brief", json={"trigger_time": "25:00"}, headers=ORIGIN).status_code == 422
    d = c.patch(f"{W}/daily-brief", json={"enabled": True, "trigger": "daily", "trigger_time": "00:00"}, headers=ORIGIN).json()
    assert d["enabled"] and d["owner"]["email"] == CEO[0] and d["next_run_at"]
    go(url, model)
    assert db.scalar(select(func.count()).select_from(WorkflowRun)) == 0        # today's slot was before it was turned on
    db.execute(update(Workflow).where(Workflow.key == "daily-brief").values(enabled_at=datetime.now(timezone.utc) - timedelta(days=2)))
    db.commit()
    go(url, model, 2)
    runs = db.scalars(select(WorkflowRun)).all()
    assert len(runs) == 1 and runs[0].trigger == "schedule" and runs[0].status == "succeeded"   # once per slot
    ceo = db.scalar(select(User).where(User.email == CEO[0]))
    assert runs[0].requested_by_user_id == ceo.id
    db.expire_all()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "workflow.enabled")).details["key"] == "daily-brief"
    assert c.patch(f"{W}/weekly-review", json={"trigger": "weekly", "trigger_weekday": None}, headers=ORIGIN).json()["detail"]["code"] == "weekday_required"


def test_api_permissions_and_views(url, model):
    v = client(url, model, who=VIEWER)
    # the read-only role sees workflows and runs but can never start, change, cancel or retry them
    assert v.get(W).status_code == 200 and v.get(f"{W}/runs").status_code == 200
    assert v.post(f"{W}/daily-brief/run", headers=ORIGIN).status_code == 403
    assert v.patch(f"{W}/daily-brief", json={"enabled": True}, headers=ORIGIN).status_code == 403
    c = client(url, model)
    items = {w["key"]: w for w in c.get(W).json()}
    assert items["daily-brief"]["steps_count"] == 3 and items["daily-brief"]["last_run"] is None
    d = c.get(f"{W}/weekly-review").json()
    assert [s["type"] for s in d["steps"]] == ["agent_task", "agent_task", "approval", "announce"]
    assert c.get(f"{W}/engine").json() == {"worker_running": False, "last_tick_at": None, "last_error": None, "poll_seconds": 15, "emergency_stop": False}
    assert c.get(f"{W}/nope").status_code == 404 and c.get(f"{W}/runs/not-a-uuid").status_code == 404
    assert c.get(f"{W}/runs", params={"status": "nope"}).status_code == 422
    assert c.post(f"{W}/daily-brief/run", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/v1/approvals", json={"action": "team.announce", "title": "x", "target": "team", "content": "x"},
                  headers=ORIGIN).json()["detail"]["code"] == "workflow_only"
    cat = {a["key"]: a for a in c.get("/api/v1/approvals/catalog").json()["actions"]}
    assert cat["team.announce"] == {"key": "team.announce", "risk": "low", "money": False, "workflow_only": True}


# ---------- Phase 11.1: finance automations (no AI) ----------

def _money_data(db):
    from decimal import Decimal

    from app.models import Client, Invoice, InvoiceItem, Payment, Quotation

    for m in (Payment, Invoice, Quotation, Client):
        db.execute(delete(m))
    cl = Client(name="Nile Shop", preferred_language="ar")
    db.add(cl)
    db.flush()
    today = datetime.now(Settings(app_env="test").company_tz).date()
    last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=5)

    def inv(title, issue, due, lines, status="issued", paid="0"):
        total = sum((Decimal(p) for _, p, _ in lines), Decimal("0"))
        i = Invoice(title=title, status=status, client_id=cl.id, customer_name=cl.name, currency="EGP", language="ar", issue_date=issue,
                    due_date=due, discount_type="none", discount_value=0, tax_rate=0, subtotal=total, discount_amount=0, tax_amount=0,
                    total=total, amount_paid=Decimal(paid))
        for n, (name, price, pricing) in enumerate(lines, 1):
            i.items.append(InvoiceItem(position=n, name=name, pricing=pricing, quantity=1, unit_price=Decimal(price), line_total=Decimal(price)))
        db.add(i)
        return i

    care = inv("Care plan", last_month, last_month + timedelta(days=7), [("Care", "2000", "monthly")], paid="2000")   # paid, monthly plan
    inv("SEO plan", last_month, last_month + timedelta(days=7), [("SEO", "6000", "monthly"), ("SEO extra", "500", "monthly")])  # overdue plan
    inv("Website", last_month, last_month + timedelta(days=7), [("Site", "25000", "fixed"), ("Care", "2000", "monthly")], paid="27000")  # not a plan
    inv("Fix", today, today + timedelta(days=2), [("Fix", "1500", "fixed")])                                                   # due soon
    inv("Old draft", last_month, last_month, [("Draft", "100", "monthly")], status="draft")                                    # not issued
    q = Quotation(title="Booking", status="sent", client_id=cl.id, customer_name=cl.name, currency="SAR", language="ar", issue_date=today,
                  valid_until=today + timedelta(days=1), discount_type="none", discount_value=0, tax_rate=0, subtotal=5500, discount_amount=0,
                  tax_amount=0, total=5500, recurring_monthly=0, recurring_yearly=0)
    q2 = Quotation(title="Old offer", status="sent", client_id=cl.id, customer_name=cl.name, currency="EGP", language="ar",
                   issue_date=today - timedelta(days=15), valid_until=today - timedelta(days=1), discount_type="none", discount_value=0,
                   tax_rate=0, subtotal=9000, discount_amount=0, tax_amount=0, total=9000, recurring_monthly=0, recurring_yearly=0)
    db.add_all([q, q2])
    db.commit()
    return care


def test_finance_watch_run(url, model, db):
    _money_data(db)
    c = client(url, model)
    r = start(c, "finance-watch")
    go(url, model)
    assert run_of(db, r["id"]).status == "succeeded"
    st = steps_of(db, r["id"])
    out = st["check"].output
    assert (out["overdue_count"], out["due_soon_count"], out["expiring_count"], out["expired_count"]) == (1, 1, 1, 1)
    assert out["overdue_total"] == "6,500 EGP" and out["attention"] is True
    assert "SEO plan" not in out["report_en"] and "Nile Shop · 6,500 EGP · " in out["report_en"] and "day(s) late" in out["report_en"]
    assert "فواتير متأخرة (1، الباقي \u20666,500 EGP\u2069)" in out["report_ar"] and "عروض انتهت امبارح (1" in out["report_ar"]
    assert "\u2068Nile Shop\u2069 · \u20666,500 EGP\u2069 · متأخرة" in out["report_ar"]
    assert st["tell_ceo"].status == "succeeded"
    ceo = db.scalar(select(User).where(User.email == CEO[0]))
    note = db.scalar(select(Notification).where(Notification.user_id == ceo.id, Notification.type == "workflow.notice"))
    assert note.params["message_ar"].startswith("فلوس محتاجة متابعة النهارده") and "INV-" in note.params["message_ar"]
    assert db.scalar(select(func.count()).select_from(AgentTask)) == 0          # no AI, no tokens
    # nothing to follow up: no notice
    from app.models import Invoice, Quotation
    db.execute(delete(Invoice))
    db.execute(delete(Quotation))
    db.execute(delete(Notification))
    db.commit()
    r2 = start(c, "finance-watch")
    go(url, model)
    st = steps_of(db, r2["id"])
    assert st["check"].output["attention"] is False and st["tell_ceo"].status == "skipped"
    assert db.scalar(select(func.count()).select_from(Notification)) == 0


def test_monthly_invoices_run_is_drafts_once(url, model, db):
    from app.models import Invoice

    care = _money_data(db)
    c = client(url, model)
    r = start(c, "monthly-invoices")
    go(url, model)
    assert run_of(db, r["id"]).status == "succeeded"
    out = steps_of(db, r["id"])["drafts"].output
    assert out["plans_count"] == 2 and out["created_count"] == 2 and out["skipped_count"] == 0 and out["total"] == "8,500 EGP"
    db.expire_all()
    drafts = db.scalars(select(Invoice).where(Invoice.repeats_invoice_id.is_not(None))).all()
    assert {d.title for d in drafts} == {"Care plan", "SEO plan"} and all(d.status == "draft" and d.amount_paid == 0 for d in drafts)
    copy = next(d for d in drafts if d.repeats_invoice_id == care.id)
    assert copy.total == 2000 and copy.items[0].pricing == "monthly" and copy.due_date - copy.issue_date == timedelta(days=7)
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "invoice.created",
                                                                       AuditLog.actor_label == "workflow: monthly invoices")) == 2
    # running it again the same month makes nothing new
    r2 = start(c, "monthly-invoices")
    go(url, model)
    out2 = steps_of(db, r2["id"])["drafts"].output
    assert out2["created_count"] == 0 and out2["skipped_count"] == 2 and steps_of(db, r2["id"])["tell_ceo"].status == "skipped"


def test_monthly_schedule_and_finance_permissions(url, model, db):
    c = client(url, model)
    r = c.patch(f"{W}/monthly-invoices", json={"trigger": "monthly", "trigger_monthday": None}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "monthday_required"
    assert c.patch(f"{W}/monthly-invoices", json={"trigger_monthday": 29}, headers=ORIGIN).status_code == 422
    r = c.patch(f"{W}/monthly-invoices", json={"trigger": "monthly", "trigger_monthday": 5, "trigger_time": "10:00", "enabled": True}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["trigger_monthday"] == 5 and d["enabled"] and d["next_run_at"]
    # a manager without invoice permissions can't turn the finance workflows on
    from app.models import Permission, Role
    eng = create_engine(url)
    with Session(eng) as s2:
        role = Role(key="wf-only", name="Workflows only")
        role.permissions = list(s2.scalars(select(Permission).where(Permission.key.in_(("workflows.read", "workflows.manage")))))
        s2.add(role)
        s2.flush()
        create_user(s2, "ops@primebitweb.com", "Ops", "Purple-Train-Window-7", ["wf-only"])
        s2.commit()
    eng.dispose()
    ops = client(url, model, ("ops@primebitweb.com", "Purple-Train-Window-7"))
    r = ops.patch(f"{W}/finance-watch", json={"enabled": True}, headers=ORIGIN)
    assert r.status_code == 403 and "invoices.read" in r.json()["detail"]["message"]



def test_team_leads_daily_run(url, model, db):
    from datetime import date as _date

    from app.models import Agent, Task

    db.execute(update(Agent).where(Agent.key == "wordpress-developer").values(status="active"))
    t = Task(title="تنفيذ إعادة تصميم الهيدر", due_date=_date.today() - timedelta(days=2))
    db.add(t)
    db.commit()
    c = client(url, model)
    r = start(c, "team-leads-daily")
    go(url, model)
    assert run_of(db, r["id"]).status == "succeeded"
    st = steps_of(db, r["id"])
    out = st["follow_up"].output
    assert out["assigned"] == 1 and out["attention"] is True and "Youssef" in out["report_en"] and t.code in out["report_en"]
    assert st["tell_ceo"].status == "succeeded"
    db.expire_all()
    assert db.get(Task, t.id).assignee_agent_id is not None
    db.delete(db.get(Task, t.id))
    db.commit()
