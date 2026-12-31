"""Phase 12.1: tasks given to AI employees — suggestion by rules, outputs made from the task (with handed-over work and
the CEO's notes), review (approve / changes → new version / reject), overdue hand-out, queue rules."""

import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.ai import work
from app.api.v1 import task_outputs
from app.cli import create_user
from app.core.approvals import get_controls
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AgentMemory, AgentTask, AIRun, AuditLog, Notification, Project, Task, TaskOutput
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
KEY = "freellmapi-test-key-1234567890"


class Model(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Model.seen.append(body)
        user = body["messages"][-1]["content"]
        note = "REQUIREMENT FROM THE CEO" in user
        report = {
            "summary": "خطة تنفيذ الهيدر الجديد" + (" بعد ملاحظة المدير" if note else ""),
            "deliverable_type": "code",
            "deliverable": "## الخطوات\n1. نعمل child theme\n2. نحط الهيدر الجديد\n\n| الجهاز | الحالة |\n|---|---|\n| موبايل | تمام |",
            "code_drafts": [{"title": "header.php", "language": "php", "where": "child theme", "code": "<?php echo esc_html( get_bloginfo( 'name' ) ); ?>"}],
            "assumptions": "1. الموقع ووردبريس 2. فيه child theme", "questions": ["لون الهيدر إيه؟"], "next_steps": ["مراجعة"],
            "risks": [], "missing_data": [],
        }
        raw = json.dumps({"model": "openai/gpt-oss-20b", "choices": [{"message": {"role": "assistant", "content": json.dumps(report, ensure_ascii=False)},
                          "finish_reason": "stop"}], "usage": {"prompt_tokens": 800, "completion_tokens": 400, "total_tokens": 1200}}).encode()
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


@pytest.fixture(scope="module")
def url():
    with temp_database("test_task_outputs") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


def settings(url, base):
    return Settings(app_env="test", database_url=url, workflow_worker=False, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY,
                    ai_model="auto", ai_timeout_seconds=5, ai_max_output_tokens=4096, ai_daily_request_limit=500, ai_daily_token_limit=500_000)


@pytest.fixture
def env(url, model, monkeypatch):
    kicks = []
    monkeypatch.setattr(task_outputs, "kick", lambda engine, s: kicks.append(1))   # run the queue by hand in tests
    eng = create_engine(url)
    with Session(eng) as db:
        for m in (TaskOutput, AgentMemory, AgentTask, AIRun, Notification, Task, Project):
            db.execute(delete(m))
        db.execute(update(Agent).where(Agent.key.in_(tuple(work.ROLES))).values(status="active"))
        c = get_controls(db)
        c.emergency_stop, c.ai_paused = False, False
        if c.emergency_stop is False and c.emergency_reason:
            c.emergency_reason = None
        db.commit()
        yield {"db": db, "eng": eng, "kicks": kicks, "s": settings(url, model)}
    eng.dispose()


def client(s, who=CEO):
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def task(c, title, **kw):
    r = c.post("/api/v1/tasks", json={"title": title, **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


def test_suggestion_by_rules_without_ai(env):
    t = lambda title, d=None: Task(title=title, description=d)  # noqa: E731
    keys = set(work.ROLES)
    assert work.suggest_agent_key(t("تنفيذ إعادة تصميم الهيدر"), keys) == ("wordpress-developer", "تصميم")
    assert work.suggest_agent_key(t("اختبار التوافق مع المتصفحات المختلفة"), keys)[0] == "wordpress-developer"
    assert work.suggest_agent_key(t("الموافقة النهائية من العميل"), keys)[0] == "project-manager"
    assert work.suggest_agent_key(t("تجهيز عرض سعر لمتجر"), keys)[0] == "sales-manager"
    assert work.suggest_agent_key(t("ترتيب ملفات المكتب"), keys) == ("executive-assistant", None)
    assert work.suggest_agent_key(t("Fix the checkout bug"), keys)[0] == "wordpress-developer"
    assert work.suggest_agent_key(t("تنفيذ إعادة تصميم الهيدر"), {"project-manager"}) == (None, None)   # only active employees are suggested


def test_output_from_the_task_with_handed_over_work(env):
    db, s = env["db"], env["s"]
    c = client(s)
    design = task(c, "تصميم الهيدر الجديد", description="لوجو يمين وقائمة شمال")
    build = task(c, f"تنفيذ إعادة تصميم الهيدر ({design['code']})", priority="high", due_date=(date.today() - timedelta(days=2)).isoformat())
    view = c.get(f"/api/v1/tasks/{build['id']}/outputs").json()
    assert view["suggestion"]["agent"]["key"] == "wordpress-developer" and view["agent"] is None and view["outputs"] == []
    assert c.post(f"/api/v1/tasks/{build['id']}/outputs", json={}, headers=ORIGIN).json()["detail"]["code"] == "no_agent"
    youssef = view["suggestion"]["agent"]["id"]
    assert c.put(f"/api/v1/tasks/{build['id']}/agent", json={"agent_id": youssef}, headers=ORIGIN).json()["ai_agent"]["id"] == youssef

    # The design task already has an approved output: it is handed over to the build task's prompt.
    d_agent = db.scalar(select(Agent).where(Agent.key == "wordpress-developer"))
    at = AgentTask(agent_id=d_agent.id, kind="work_task", status="succeeded", report={"summary": "تصميم معتمد", "deliverable": "الهيدر: خلفية كحلي ولوجو أبيض"},
                   finished_at=db.scalar(select(Task.created_at).where(Task.id == design["id"])))
    db.add(at)
    db.flush()
    db.add(TaskOutput(task_id=design["id"], version=1, agent_id=d_agent.id, agent_task_id=at.id, status="approved",
                      reviewed_at=at.finished_at))
    db.commit()

    r = c.post(f"/api/v1/tasks/{build['id']}/outputs", json={"instructions": "استخدم ألوان البراند"}, headers=ORIGIN)
    assert r.status_code == 202 and r.json()["outputs"][0]["status"] == "queued" and env["kicks"]
    assert c.post(f"/api/v1/tasks/{build['id']}/outputs", json={}, headers=ORIGIN).json()["detail"]["code"] == "output_in_progress"
    assert work.process_queue(env["eng"], s) == 1
    out = c.get(f"/api/v1/tasks/{build['id']}/outputs").json()["outputs"][0]
    assert out["status"] == "ready" and out["version"] == 1 and out["agent"]["key"] == "wordpress-developer"
    rep = out["report"]
    assert rep["deliverable_type"] == "code" and "| موبايل | تمام |" in rep["deliverable"]       # Markdown keeps its lines
    assert rep["assumptions"] == ["الموقع ووردبريس", "فيه child theme"] and rep["code_drafts"][0]["title"] == "header.php"
    assert out["run"]["tokens"] == 1200 and out["checks"]["unknown_refs"] == []
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "الهيدر: خلفية كحلي ولوجو أبيض" in prompt and "استخدم ألوان البراند" in prompt and build["code"] in prompt
    assert "ceo@primebitweb.com" not in prompt
    n = db.scalar(select(Notification).where(Notification.type == "task.output_ready"))
    assert n is not None and n.link == f"/tasks/{build['id']}"
    item = next(x for x in c.get("/api/v1/tasks", params={"limit": 50}).json()["items"] if x["id"] == build["id"])
    assert item["ai_agent"]["key"] if "key" in item["ai_agent"] else True
    assert item["ai_output"] == "ready"


def test_review_changes_makes_a_new_version_then_approve_closes(env):
    s = env["s"]
    c = client(s)
    t = task(c, "اختبار التوافق مع المتصفحات المختلفة")
    agent = c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["suggestion"]["agent"]["id"]
    c.put(f"/api/v1/tasks/{t['id']}/agent", json={"agent_id": agent}, headers=ORIGIN)
    c.post(f"/api/v1/tasks/{t['id']}/outputs", json={}, headers=ORIGIN)
    work.process_queue(env["eng"], s)
    v1 = c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["outputs"][0]
    base = f"/api/v1/tasks/{t['id']}/outputs/{v1['id']}/review"
    assert c.post(base, json={"decision": "changes"}, headers=ORIGIN).json()["detail"]["code"] == "note_required"
    v = client(s, VIEWER)
    assert v.post(base, json={"decision": "approve"}, headers=ORIGIN).status_code == 403
    r = c.post(base, json={"decision": "changes", "note": "ضيف سفاري على الآيفون"}, headers=ORIGIN).json()
    assert [o["status"] for o in r["outputs"]] == ["queued", "changes_requested"] and r["outputs"][0]["instructions"] == "ضيف سفاري على الآيفون"
    assert c.post(base, json={"decision": "approve"}, headers=ORIGIN).json()["detail"]["code"] == "output_not_ready"
    work.process_queue(env["eng"], s)
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "ضيف سفاري على الآيفون" in prompt and "earlier_versions" in prompt
    v2 = c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["outputs"][0]
    assert v2["version"] == 2 and v2["status"] == "ready" and "بعد ملاحظة المدير" in v2["report"]["summary"]
    done = c.post(f"/api/v1/tasks/{t['id']}/outputs/{v2['id']}/review", json={"decision": "approve", "close_task": True}, headers=ORIGIN).json()
    assert done["outputs"][0]["status"] == "approved" and done["outputs"][0]["reviewed_by"]["full_name"] == "Test CEO"
    assert c.get(f"/api/v1/tasks/{t['id']}").json()["status"] == "done"
    assert c.post(f"/api/v1/tasks/{t['id']}/outputs", json={}, headers=ORIGIN).json()["detail"]["code"] == "task_done"
    actions = [a for a, in env["db"].execute(select(AuditLog.action).where(AuditLog.entity_id == t["id"]))]
    assert {"task.agent_assigned", "task.output_requested", "task.output_reviewed"} <= set(actions)


def test_handout_overdue_preview_then_apply_and_start(env):
    s = env["s"]
    c = client(s)
    past = (date.today() - timedelta(days=3)).isoformat()
    a = task(c, "الموافقة النهائية من العميل", due_date=past)
    b = task(c, "تنفيذ إعادة تصميم الهيدر", due_date=past)
    task(c, "مش متأخرة", due_date=(date.today() + timedelta(days=3)).isoformat())
    prev = c.post("/api/v1/tasks/handout-overdue", json={}, headers=ORIGIN).json()["tasks"]
    assert {(x["task"]["code"], x["agent"]["key"]) for x in prev} == {(a["code"], "project-manager"), (b["code"], "wordpress-developer")}
    assert not any(x["assigned"] for x in prev) and c.get(f"/api/v1/tasks/{a['id']}").json()["ai_agent"] is None
    done = c.post("/api/v1/tasks/handout-overdue", json={"apply": True, "run": True, "task_ids": [a["id"]]}, headers=ORIGIN).json()["tasks"]
    assert done == [{**done[0], "assigned": True, "started": True}] and done[0]["task"]["code"] == a["code"]
    assert c.get(f"/api/v1/tasks/{b['id']}").json()["ai_agent"] is None                       # only the chosen one
    assert work.process_queue(env["eng"], s) == 1
    assert c.get(f"/api/v1/tasks/{a['id']}/outputs").json()["outputs"][0]["status"] == "ready"
    v = client(s, VIEWER)
    assert v.post("/api/v1/tasks/handout-overdue", json={}, headers=ORIGIN).status_code == 403


def test_queue_waits_during_emergency_stop_and_fails_cleanly_without_ai(env):
    db, s = env["db"], env["s"]
    c = client(s)
    t = task(c, "تنفيذ الفوتر")
    c.put(f"/api/v1/tasks/{t['id']}/agent", json={"agent_id": c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["suggestion"]["agent"]["id"]}, headers=ORIGIN)
    c.post(f"/api/v1/tasks/{t['id']}/outputs", json={}, headers=ORIGIN)
    ctl = get_controls(db)
    ctl.emergency_stop, ctl.emergency_reason = True, "test"
    db.commit()
    assert work.process_queue(env["eng"], s) == 0
    assert c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["outputs"][0]["status"] == "queued"
    ctl.emergency_stop, ctl.emergency_reason = False, None
    db.commit()
    broken = Settings(**{**s.model_dump(), "ai_base_url": "http://127.0.0.1:9/v1", "ai_api_key": KEY})
    assert work.process_queue(env["eng"], broken) == 1
    out = c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["outputs"][0]
    assert out["status"] == "failed" and out["error_code"]
    assert c.post(f"/api/v1/tasks/{t['id']}/outputs", json={}, headers=ORIGIN).status_code == 202   # try again: version 2
    assert c.get(f"/api/v1/tasks/{t['id']}/outputs").json()["outputs"][0]["version"] == 2
