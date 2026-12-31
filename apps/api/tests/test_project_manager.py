"""Phase 9.1: the Project Manager (Karim) — project reviews, plans, and adding a plan to a project.

A local HTTP server answers like FreeLLMAPI and records what it was sent, so the tests check both
what reached the model (and what did not: other projects, contact details) and how the answer is checked.
"""

import json
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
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
    AuditLog,
    Client,
    Notification,
    Project,
    ProjectMilestone,
    Task,
    User,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
)
from app.workflows.definitions import parse_steps
from app.workflows.worker import tick
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

KEY = "freellmapi-" + "ab" * 24
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
PM = "/api/v1/agents/project-manager"
EA = "/api/v1/agents/executive-assistant"
PM_TOOLS = ["projects.overview", "tasks.overview", "project.detail", "team.workload"]


class Model(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Model.seen.append(body)
        user = body["messages"][-1]["content"]
        data = user.split("DATA:", 1)[-1]
        prj = re.findall(r"PRJ-\d{4,}", data)
        tsk = re.findall(r"TSK-\d{4,}", data)
        report = {
            "summary": "مشروع متأخر محتاج متابعة.",
            "projects": [{"ref": prj[0] if prj else None, "name": "Store", "health": "RED", "why": "milestone late",
                          "next_steps": "Call the client"}],                 # a string where a list is expected
            "deadlines": [{"title": "Late task", "ref": tsk[0] if tsk else None, "state": "late"}],
            "blockers": ["Waiting for content"],                              # a string where an object is expected
            "assignments": [{"ref": tsk[0] if tsk else None, "title": "x", "owner": "Test CEO", "why": "free"},
                            {"ref": "TSK-9999", "title": "invented", "owner": "Hassan Ghost"}],
            "risks": [], "missing_data": [], "proposed_actions": [],
        }
        if "delivery plan" in user:
            report["plan"] = [
                {"title": "Design", "due": "2027-01-20", "tasks": [
                    {"title": "Wireframes", "priority": "HIGH", "due": "2027-01-10", "owner": "test ceo", "acceptance": "Approved by client"},
                    {"title": "Style guide", "owner": "Hassan Ghost", "due": "next week"}]},   # unknown person, bad date
                {"title": "Build", "tasks": ["Theme setup"]},                                   # a plain string task
                {"title": "Launch", "due": "2027-02-01", "tasks": []},
            ]
        if "QUESTION FROM THE CEO" in user:
            report["answer"] = "المشروع متأخر أسبوع."
        text = json.dumps(report, ensure_ascii=False)
        raw = json.dumps({"model": "openai/gpt-oss-20b", "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 700, "completion_tokens": 300, "total_tokens": 1000}}).encode()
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
    with temp_database("test_pm") as u:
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


def client(url, base, who=CEO):
    s = Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY, ai_model="auto",
                 ai_timeout_seconds=5, ai_max_output_tokens=4096, ai_daily_request_limit=500, ai_daily_token_limit=500_000)
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(autouse=True)
def clean(db):
    for m in (WorkflowRunStep, WorkflowRun, AgentMemory, AgentTask, AIRun, Notification, Task, ProjectMilestone, Project, Client):
        db.execute(delete(m))
    db.execute(update(Agent).where(Agent.key.in_(("project-manager", "executive-assistant"))).values(status="active"))
    db.execute(update(Agent).where(Agent.key == "project-manager").values(
        tools=PM_TOOLS, permissions=["company.read", "drafts.create"], memory_config={"enabled": True, "recent_reports": 3}))
    db.commit()
    Model.seen.clear()


def seed(db):
    """Two active projects; the first has a late milestone, a late assigned task and an unassigned one."""
    ceo = db.scalar(select(User).where(User.email == CEO[0]))
    today = datetime.now(timezone(timedelta(hours=2))).date()
    cl = Client(name="Tamr Store", email="owner@tamr.example", phone="+201001234567")
    db.add(cl)
    db.flush()
    a = Project(name="Tamr WooCommerce", client_id=cl.id, status="in_progress", due_date=today + timedelta(days=30), manager_user_id=ceo.id)
    b = Project(name="Other Clinic Site", status="planning")
    db.add_all([a, b])
    db.flush()
    db.add(ProjectMilestone(project_id=a.id, title="Discovery", due_date=today - timedelta(days=2), position=0))
    late = Task(title="Product import", project_id=a.id, due_date=today - timedelta(days=4), assignee_user_id=ceo.id, priority="high")
    db.add_all([late, Task(title="Payment page", project_id=a.id), Task(title="Clinic homepage", project_id=b.id)])
    db.commit()
    for x in (a, b, late):
        db.refresh(x)
    return a, b, late


def give(c, kind, **kw):
    return c.post(f"{PM}/tasks", json={"kind": kind, **kw}, headers=ORIGIN)


# ---------- runtime ----------

def test_runtime_info(url, model):
    r = client(url, model).get(f"{PM}/runtime").json()
    assert r["available"] and r["kinds"] == ["project_review", "project_plan", "question"]
    assert r["project_kinds"] == ["project_review", "project_plan", "question"] and r["needs_project"] == ["project_plan"]
    assert {t["key"] for t in r["tools"] if t["assigned"] and t["permitted"]} == set(PM_TOOLS)


# ---------- reviews ----------

def test_review_all_projects_reads_company_lists_and_checks_people(url, model, db):
    a, b, late = seed(db)
    t = give(client(url, model), "project_review").json()
    assert t["status"] == "succeeded" and t["project"] is None
    assert {x["key"] for x in t["tools"]} == {"projects.overview", "tasks.overview", "team.workload"}  # not project.detail
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "all active projects" in prompt and a.code in prompt and b.code in prompt
    assert "owner@tamr.example" not in prompt and "+201001234567" not in prompt  # never contact details
    team = next(x for x in t["tools"] if x["key"] == "team.workload")["data"]
    ceo_row = next(p for p in team["people"] if p["name"] == "Test CEO")
    assert ceo_row["open_tasks"] == 1 and ceo_row["overdue"] == 1 and team["unassigned_open_tasks"] == 2
    rep = t["report"]
    assert rep["projects"][0]["health"] == "off_track" and rep["projects"][0]["next_steps"] == ["Call the client"]
    assert rep["blockers"] == [{"title": "Waiting for content", "ref": None, "owner": None, "suggestion": None}]
    assert t["checks"]["unknown_people"] == ["Hassan Ghost"] and "TSK-9999" in t["checks"]["unknown_refs"]
    assert late.code in t["checks"]["refs_checked"]


def test_review_one_project_reads_only_that_project(url, model, db):
    a, b, late = seed(db)
    t = give(client(url, model), "project_review", project_id=str(a.id)).json()
    assert t["status"] == "succeeded" and t["project"] == {"id": str(a.id), "code": a.code, "name": a.name}
    assert {x["key"] for x in t["tools"]} == {"project.detail", "team.workload"}
    detail = next(x for x in t["tools"] if x["key"] == "project.detail")["data"]
    assert detail["code"] == a.code and detail["tasks_total"] == 2 and detail["tasks_overdue"] == 1 and detail["tasks_unassigned"] == 1
    assert detail["milestones"][0]["days_overdue"] == 2 and detail["client"] == "Tamr Store"
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert f"the project {a.code}" in prompt and b.code not in prompt and "Clinic homepage" not in prompt  # nothing else
    items = client(url, model).get(f"{PM}/tasks").json()["items"]
    assert items[0]["project"]["code"] == a.code


def test_kind_and_project_rules(url, model, db):
    a, _, _ = seed(db)
    c = client(url, model)
    assert give(c, "project_plan").json()["detail"]["code"] == "project_required"
    assert give(c, "project_review", project_id="00000000-0000-0000-0000-000000000000").json()["detail"]["code"] == "invalid_project"
    r = c.post(f"{EA}/tasks", json={"kind": "project_plan", "project_id": str(a.id)}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "kind_not_supported"
    r = c.post(f"{EA}/tasks", json={"kind": "daily_brief", "project_id": str(a.id)}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "project_not_supported"
    assert give(c, "daily_brief").json()["detail"]["code"] == "kind_not_supported"
    assert not Model.seen  # nothing reached the model
    q = give(c, "question", question="متى نسلّم؟", project_id=str(a.id)).json()
    assert q["status"] == "succeeded" and q["report"]["answer"] == "المشروع متأخر أسبوع." and q["input_text"] == "متى نسلّم؟"
    assert client(url, model, VIEWER).post(f"{PM}/tasks", json={"kind": "project_review"}, headers=ORIGIN).status_code == 403


# ---------- plans ----------

def test_plan_is_a_draft_until_added(url, model, db):
    a, _, _ = seed(db)
    c = client(url, model)
    t = give(c, "project_plan", project_id=str(a.id)).json()
    plan = t["report"]["plan"]
    assert [m["title"] for m in plan] == ["Design", "Build", "Launch"]
    assert plan[0]["tasks"][0] == {"title": "Wireframes", "priority": "high", "due": "2027-01-10", "owner": "test ceo", "acceptance": "Approved by client"}
    assert plan[0]["tasks"][1]["due"] is None and plan[1]["tasks"] == [{"title": "Theme setup", "priority": "normal", "due": None, "owner": None, "acceptance": None}]
    assert t["checks"]["unknown_people"] == ["Hassan Ghost"]          # "test ceo" matches Test CEO, case ignored
    # nothing was added by the AI
    assert db.scalar(select(func.count()).select_from(ProjectMilestone).where(ProjectMilestone.project_id == a.id)) == 1
    assert db.scalar(select(func.count()).select_from(Task).where(Task.project_id == a.id)) == 2


def test_apply_plan(url, model, db):
    a, _, _ = seed(db)
    c = client(url, model)
    t = give(c, "project_plan", project_id=str(a.id)).json()
    apply = f"{PM}/tasks/{t['id']}/apply-plan"
    assert client(url, model, VIEWER).post(apply, json={"milestones": [0]}, headers=ORIGIN).status_code == 403
    assert c.post(apply, json={"milestones": [5]}, headers=ORIGIN).json()["detail"]["code"] == "invalid_milestone"
    assert c.post(apply, json={"milestones": []}, headers=ORIGIN).status_code == 422
    r = c.post(apply, json={"milestones": [0, 1]}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    applied = r.json()["checks"]["applied"]
    assert applied["milestones"] == ["Design", "Build"] and len(applied["tasks"]) == 3 and applied["by"] == "Test CEO"
    db.expire_all()
    ms = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == a.id).order_by(ProjectMilestone.position)))
    assert [(m.title, m.position) for m in ms] == [("Discovery", 0), ("Design", 1), ("Build", 2)]   # added after the existing one
    assert ms[1].due_date == date(2027, 1, 20)
    tasks = {x.title: x for x in db.scalars(select(Task).where(Task.project_id == a.id))}
    ceo = db.scalar(select(User).where(User.email == CEO[0]))
    assert tasks["Wireframes"].assignee_user_id == ceo.id and tasks["Wireframes"].priority == "high" and tasks["Wireframes"].due_date == date(2027, 1, 10)
    assert tasks["Style guide"].assignee_user_id is None                        # an unknown person is never assigned
    assert "Approved by client" in tasks["Wireframes"].description and t["code"] in tasks["Wireframes"].description
    assert tasks["Theme setup"].status == "todo"
    # Phase 12.2: each task is linked to its milestone
    assert tasks["Wireframes"].milestone_id == ms[1].id and tasks["Theme setup"].milestone_id == ms[2].id
    # once only
    again = c.post(apply, json={"milestones": [2]}, headers=ORIGIN)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "plan_already_applied"
    e = db.scalar(select(AuditLog).where(AuditLog.action == "agent.plan_applied"))
    assert e.details["project"] == a.code and e.details["task"] == t["code"] and len(e.details["tasks"]) == 3
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "task.created")) >= 3
    # a review has no plan to add
    rv = give(c, "project_review", project_id=str(a.id)).json()
    assert c.post(f"{PM}/tasks/{rv['id']}/apply-plan", json={"milestones": [0]}, headers=ORIGIN).json()["detail"]["code"] == "no_plan"


# ---------- workflows ----------

def test_workflow_steps_must_fit_the_employee():
    ok = [{"key": "r", "type": "agent_task", "title": {"en": "R", "ar": "ر"}, "agent": "project-manager", "kind": "project_review"}]
    assert parse_steps(ok, agents={"project-manager"})
    with pytest.raises(ValueError, match="does not do"):
        parse_steps([{**ok[0], "kind": "daily_brief"}], agents={"project-manager"})
    with pytest.raises(ValueError):   # a plan needs a chosen project, so it cannot be a workflow step
        parse_steps([{**ok[0], "kind": "project_plan"}], agents={"project-manager"})


def test_weekly_projects_review_workflow(url, model, db):
    seed(db)
    c = client(url, model)
    assert c.patch("/api/v1/workflows/projects-review", json={"enabled": True}, headers=ORIGIN).status_code == 200
    r = c.post("/api/v1/workflows/projects-review/run", headers=ORIGIN).json()
    s = Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=model, ai_api_key=KEY, ai_model="auto",
                 ai_timeout_seconds=5, ai_max_output_tokens=4096, ai_daily_request_limit=500, ai_daily_token_limit=500_000)
    e = create_engine(url)
    try:
        tick(e, s)
    finally:
        e.dispose()
    db.expire_all()
    run = db.get(WorkflowRun, uuid.UUID(r["id"]))
    assert run.status == "succeeded", (run.error_code, run.error_message)
    assert len(Model.seen) == 1                                        # one AI request for the whole run
    steps = {x.step_key: x for x in db.scalars(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id))}
    assert steps["review"].output["projects_at_risk_count"] == 1 and steps["at_risk"].status == "succeeded"
    assert "Store" in steps["at_risk"].output["message_en"]
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.type == "workflow.notice")) == 2
    wf = db.scalar(select(Workflow).where(Workflow.key == "projects-review"))
    wf.enabled, wf.owner_user_id, wf.enabled_at = False, None, None
    db.commit()
