"""Phase 12.3: team leaders — default leads, follow-up (hand out within the team, report), auto-start, settings."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.ai import work
from app.api.v1 import team_leads as team_api
from app.cli import create_user
from app.core.config import Settings
from app.core.team_leads import run_all
from app.main import create_app
from app.models import Agent, AgentTask, AuditLog, Department, Task, TaskOutput
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
D = "/api/v1/departments"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_team_leads") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def db(url, monkeypatch):
    kicks = []
    monkeypatch.setattr(team_api, "kick", lambda e, s: kicks.append(1))
    eng = create_engine(url)
    with Session(eng) as s:
        for m in (TaskOutput, AgentTask, Task):
            s.execute(delete(m))
        s.execute(update(Agent).where(Agent.key.in_(tuple(work.ROLES))).values(status="active"))
        s.execute(update(Department).values(auto_assign=True, auto_start=False))
        s.commit()
        s.info["kicks"] = kicks
        yield s
    eng.dispose()


def settings(url, ai=False):
    extra = dict(ai_provider="freellmapi", ai_base_url="http://127.0.0.1:9/v1", ai_api_key="freellmapi-test-key-1234567890", ai_model="auto") if ai else {}
    return Settings(app_env="test", database_url=url, workflow_worker=False, **extra)


def client(url, who=CEO, ai=False):
    c = TestClient(create_app(settings(url, ai)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def add(db, title, days=-1):
    t = Task(title=title, due_date=date.today() + timedelta(days=days) if days is not None else None)
    db.add(t)
    db.commit()
    return t


def test_default_team_leaders(db):
    leads = {d.key: db.get(Agent, d.head_agent_id).key if d.head_agent_id else None for d in db.scalars(select(Department))}
    assert leads["executive"] == "executive-assistant" and leads["sales"] == "sales-manager"
    assert leads["operations"] == "project-manager" and leads["engineering"] == "wordpress-developer"
    assert leads["marketing"] == "marketing-specialist" and leads["support"] == "support-specialist" and leads["finance-hr-admin"] == "finance-admin"


def test_followup_hands_out_within_the_team(url, db):
    c = client(url)
    header = add(db, "تنفيذ إعادة تصميم الهيدر", -2)
    later = add(db, "تصميم صفحة من نحن", 10)                       # not due soon: left for later
    quote = add(db, "تجهيز عرض سعر لمتجر الورد", 0)
    research = add(db, "بحث عن منافسين متجر الورد", 1)
    look = c.get(f"{D}/engineering/team").json()                   # looking changes nothing
    assert look["lead"]["key"] == "wordpress-developer" and look["unassigned_count"] == 2 and look["assigned"] == []
    r = c.post(f"{D}/engineering/followup", headers=ORIGIN).json()
    assert [x["code"] for x in r["assigned"]] == [header.code] and r["unassigned_count"] == 1 and r["overdue_count"] == 1
    db.expire_all()
    assert db.get(Task, header.id).assignee_agent_id is not None and db.get(Task, later.id).assignee_agent_id is None
    e = db.scalar(select(AuditLog).where(AuditLog.action == "task.agent_assigned", AuditLog.entity_id == header.id))
    assert e.actor_type == "agent" and e.actor_label == "Youssef" and e.details["by_team_lead"] == "wordpress-developer"
    s = c.post(f"{D}/sales/followup", headers=ORIGIN).json()        # Laila hands research to Omar, keeps the quotation
    got = {x["code"]: x["agent"]["key"] for x in s["assigned"]}
    assert got == {quote.code: "sales-manager", research.code: "sales-researcher"}
    assert db.info["kicks"] == []                                   # auto_start off: no AI


def test_report_and_review_states(url, db):
    a = add(db, "تنفيذ الفوتر", -3)
    b = add(db, "اختبار المتصفحات", -1)
    youssef = db.scalar(select(Agent).where(Agent.key == "wordpress-developer"))
    a.assignee_agent_id = b.assignee_agent_id = youssef.id
    db.add_all([TaskOutput(task_id=a.id, version=1, agent_id=youssef.id, status="ready"),
                TaskOutput(task_id=b.id, version=1, agent_id=youssef.id, status="failed", error_code="ai_unreachable")])
    db.commit()
    r = run_all(db, settings(url), user=None, now=__import__("datetime").datetime.now(__import__("datetime").timezone.utc), apply=False)
    eng = next(x for x in r["departments"] if x["department"]["key"] == "engineering")
    assert (eng["waiting_review_count"], eng["failed_count"], eng["overdue_count"]) == (1, 1, 2)
    assert r["attention"] and "1 waiting for your review" in r["report_en"] and "1 مستنية مراجعتك" in r["report_ar"] and a.code in r["report_ar"]


def test_auto_start_and_settings(url, db):
    c = client(url, ai=True)
    youssef = db.scalar(select(Agent).where(Agent.key == "wordpress-developer"))
    laila = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    assert c.put(f"{D}/engineering/team", json={"lead_agent_id": str(laila.id)}, headers=ORIGIN).json()["detail"]["code"] == "invalid_head_agent"
    v = client(url, VIEWER)
    assert v.put(f"{D}/engineering/team", json={"auto_start": True}, headers=ORIGIN).status_code == 403
    assert v.post(f"{D}/engineering/followup", headers=ORIGIN).status_code == 403
    r = c.put(f"{D}/engineering/team", json={"auto_start": True, "lead_agent_id": str(youssef.id)}, headers=ORIGIN).json()
    assert r["auto_start"] is True
    tasks = [add(db, f"تنفيذ صفحة {i}", -1) for i in range(5)]
    r = c.post(f"{D}/engineering/followup", headers=ORIGIN).json()
    assert len(r["assigned"]) == 5 and len(r["started"]) == 3 and db.info["kicks"] == [1]       # at most 3 started per day
    db.expire_all()
    assert db.scalar(select(TaskOutput).where(TaskOutput.task_id == tasks[0].id)).status == "queued"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "department.team_updated")).details["changes"]["auto_start"] == [False, True]
