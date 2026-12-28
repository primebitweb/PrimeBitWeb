"""Phase 6: AI infrastructure.

The provider layer is exercised over real HTTP against a small local server that answers the way
FreeLLMAPI does (checked in its source: Bearer unified key, 401 `authentication_error`, 502
`provider_error`, 429 + Retry-After when busy, OpenAI chat-completion shape with `usage`).
The model name picks the behaviour. A real request to a real provider is done on the CEO's PC
(see docs/phase-6-report.md): this file proves our side handles every answer correctly.
"""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import Session

from app.ai.client import AIError, complete, usage_today
from app.ai.providers import OpenAICompatibleProvider, ProviderError
from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AIRun, AuditLog, Notification, SystemControl
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

KEY = "freellmapi-test-secret-7f3a9c"
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
GOOD = json.dumps({"ok": True, "message": "أهلاً بفريق PrimeBitWeb!"}, ensure_ascii=False)


class Stub(BaseHTTPRequestHandler):
    seen: list[dict] = []
    calls: dict[str, int] = {}

    def log_message(self, *a):  # quiet
        pass

    def _send(self, status, body, ctype="application/json", headers=None):
        raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _auth(self) -> bool:
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            self._send(401, {"error": {"message": "Invalid API key. Get yours from the dashboard.", "type": "authentication_error"}})
            return False
        return True

    def do_GET(self):
        if not self._auth():
            return
        if self.path.startswith("/v1/models"):
            Stub.seen.append({"path": self.path})
            return self._send(200, {"object": "list", "data": [{"id": "groq/llama-3.3-70b", "owned_by": "groq"}, {"id": "auto", "owned_by": "freellmapi"}]})
        self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if not self._auth():
            return
        Stub.seen.append(body)
        model = body.get("model", "")
        n = Stub.calls[model] = Stub.calls.get(model, 0) + 1

        def ok(text, usage=True, model_used="groq/llama-3.3-70b"):
            out = {"id": "chatcmpl-1", "object": "chat.completion", "model": model_used,
                   "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}
            if usage:
                out["usage"] = {"prompt_tokens": 40, "completion_tokens": 12, "total_tokens": 52}
            return self._send(200, out)

        if model == "slow":
            time.sleep(3)
            return ok(GOOD)
        if model == "broken":
            return self._send(502, {"error": {"message": "Provider error (Groq): upstream 500", "type": "provider_error"}, "execution_id": "x"})
        if model == "busy":
            return self._send(429, {"error": {"message": "All free providers are cooling down", "type": "rate_limit_error"}}, headers={"Retry-After": "42"})
        if model == "unknown":
            return self._send(404, {"error": {"message": "Model 'unknown' not found", "type": "invalid_request_error", "code": "model_not_found"}})
        if model == "notjson":
            return self._send(200, "<html>proxy page</html>", ctype="text/html")
        if model == "empty":
            return ok("   ")
        if model == "leaky":
            return self._send(500, {"error": {"message": f"bad key {KEY} rejected upstream", "type": "provider_error"}})
        if model == "nofmt" and "response_format" in body:
            return self._send(400, {"error": {"message": "response_format is not supported by this model", "type": "invalid_request_error"}})
        if model == "fixjson":
            return ok("Sure! here you go" if n == 1 else f"```json\n{GOOD}\n```")
        if model == "badjson":
            return ok('{"ok": "maybe"}')
        if model == "nousage":
            return ok(GOOD, usage=False)
        return ok(GOOD)


@pytest.fixture(scope="module")
def stub():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_ai") as u:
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


@pytest.fixture(autouse=True)
def clean(db):
    db.execute(delete(AIRun))
    db.execute(delete(Notification))
    db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None, ai_paused=False, ai_pause_reason=None))
    db.commit()
    Stub.seen.clear()
    Stub.calls.clear()


def settings(url, base, **kw):
    """Everything AI-related is given here, so the developer's own .env (with a real key) never changes the tests."""
    values = dict(app_env="test", database_url=url, ai_provider="freellmapi", ai_base_url=base, ai_api_key=KEY, ai_model="auto",
                  ai_timeout_seconds=5, ai_max_output_tokens=1024, ai_daily_request_limit=500, ai_daily_token_limit=500_000)
    values.update(kw)
    return Settings(**values)


def client(url, base, who=CEO, **kw):
    c = TestClient(create_app(settings(url, base, **kw)))
    if who:
        assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Check(BaseModel):
    ok: bool
    message: str


MSG = [{"role": "user", "content": "Connection test"}]


# ---------- settings ----------

@pytest.fixture
def no_ai_env(monkeypatch):
    """Defaults as on a fresh install: ignore AI_* from the environment and from .env."""
    import os
    for k in list(os.environ):
        if k.upper().startswith("AI_"):
            monkeypatch.delenv(k)
    return {"_env_file": None}


def test_settings_defaults_and_validation(url, no_ai_env):
    s = Settings(app_env="test", database_url=url, ai_provider="freellmapi", ai_api_key=KEY, **no_ai_env)
    assert s.ai_base_url_effective == "http://127.0.0.1:31415/v1" and s.ai_model_effective == "auto"
    s2 = Settings(app_env="test", database_url=url, ai_provider="openai_compatible", ai_base_url="http://host:9000/v1/", **no_ai_env)
    assert s2.ai_base_url_effective == "http://host:9000/v1" and s2.ai_model_effective == ""
    with pytest.raises(ValueError):
        Settings(app_env="test", database_url=url, ai_base_url="ftp://x", **no_ai_env)
    assert KEY not in repr(s) and KEY not in str(s.model_dump())   # SecretStr hides the key


# ---------- provider over HTTP ----------

def test_success_structured_with_usage(db, url, stub):
    r = complete(db, MSG, purpose="t", schema=Check, settings=settings(url, stub))
    assert r.data.ok is True and "PrimeBitWeb" in r.data.message and r.attempts == 1
    assert r.model_used == "groq/llama-3.3-70b" and r.usage.total_tokens == 52
    sent = Stub.seen[-1]
    assert sent["model"] == "auto" and sent["response_format"] == {"type": "json_object"} and sent["stream"] is False
    assert sent["messages"][0]["role"] == "system" and "JSON schema" in sent["messages"][0]["content"]
    run = db.get(AIRun, r.run_id)
    assert (run.status, run.purpose, run.provider, run.model, run.model_used) == ("success", "t", "freellmapi", "auto", "groq/llama-3.3-70b")
    assert run.total_tokens == 52 and run.usage_reported and run.structured and run.latency_ms >= 0 and run.finished_at
    assert run.input_preview == "Connection test" and "PrimeBitWeb" in run.output_preview


def test_invalid_key(db, url, stub):
    s = settings(url, stub)
    s.ai_api_key = type(s.ai_api_key)("freellmapi-wrong")
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", settings=s)
    assert e.value.code == "ai_auth_failed" and e.value.status == 502
    run = db.get(AIRun, e.value.run_id)
    assert run.status == "error" and run.http_status == 401 and run.error_code == "ai_auth_failed"


@pytest.mark.parametrize("model,code,http", [
    ("broken", "ai_provider_error", 502), ("busy", "ai_rate_limited", 429), ("unknown", "ai_model_not_found", 404),
    ("notjson", "ai_bad_response", 200), ("empty", "ai_empty_response", 200),
])
def test_provider_failures(db, url, stub, model, code, http):
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", model=model, settings=settings(url, stub))
    assert e.value.code == code
    run = db.get(AIRun, e.value.run_id)
    assert run.status == "error" and run.error_code == code and run.http_status == http and run.finished_at
    if model == "busy":
        assert e.value.retry_after == 42


def test_unreachable_and_timeout(db, url, stub):
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", settings=settings(url, f"http://127.0.0.1:{free_port()}/v1"))
    assert e.value.code == "ai_unreachable" and "127.0.0.1" in e.value.message
    t0 = time.monotonic()
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", model="slow", timeout=1, settings=settings(url, stub))
    assert e.value.code == "ai_timeout" and e.value.status == 504 and time.monotonic() - t0 < 2.5
    assert db.get(AIRun, e.value.run_id).error_code == "ai_timeout"


def test_structured_output_is_repaired_once_then_refused(db, url, stub):
    r = complete(db, MSG, purpose="t", model="fixjson", schema=Check, settings=settings(url, stub))
    assert r.data.ok is True and r.attempts == 2 and r.usage.total_tokens == 104
    assert "did not match the schema" in Stub.seen[-1]["messages"][-1]["content"]
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", model="badjson", schema=Check, settings=settings(url, stub))
    run = db.get(AIRun, e.value.run_id)
    assert e.value.code == "ai_invalid_output" and run.attempts == 2 and run.output_preview == '{"ok": "maybe"}'


def test_json_mode_falls_back_when_model_rejects_it(db, url, stub):
    r = complete(db, MSG, purpose="t", model="nofmt", schema=Check, settings=settings(url, stub))
    assert r.data.ok and r.attempts == 2 and "response_format" not in Stub.seen[-1]


def test_missing_usage_is_recorded_as_not_reported(db, url, stub):
    r = complete(db, MSG, purpose="t", model="nousage", settings=settings(url, stub))
    run = db.get(AIRun, r.run_id)
    assert r.usage is None and run.usage_reported is False and run.total_tokens is None


def test_key_never_stored_or_returned(db, url, stub):
    with pytest.raises(AIError) as e:
        complete(db, [{"role": "user", "content": f"my key is {KEY}"}], purpose="t", model="leaky", settings=settings(url, stub))
    assert KEY not in e.value.message and "[hidden]" in e.value.message
    run = db.get(AIRun, e.value.run_id)
    for v in (run.error_message, run.input_preview, run.output_preview):
        assert v is None or KEY not in v
    c = client(url, stub)
    for path in ("/api/v1/ai/status", "/api/v1/ai/runs", f"/api/v1/ai/runs/{run.id}"):
        assert KEY not in c.get(path).text
    c.post("/api/v1/ai/test", json={"model": "leaky"}, headers=ORIGIN)
    assert KEY not in c.get("/api/v1/ai/runs").text
    db.expire_all()
    assert all(KEY not in json.dumps(a.details, ensure_ascii=False) for a in db.scalars(select(AuditLog)))


def test_models_list(url, stub):
    c = client(url, stub)
    r = c.get("/api/v1/ai/models").json()
    assert [m["id"] for m in r["models"]] == ["auto", "groq/llama-3.3-70b"] and r["current"] == "auto"
    assert Stub.seen[-1]["path"] == "/v1/models?available=true"     # FreeLLMAPI: only models it can serve now
    bad = client(url, stub)
    bad.app.state.settings.ai_api_key = type(bad.app.state.settings.ai_api_key)("nope")
    assert bad.get("/api/v1/ai/models").json()["detail"]["code"] == "ai_auth_failed"


def test_provider_public_url_hides_credentials():
    p = OpenAICompatibleProvider("openai_compatible", "http://user:pass@host:9000/v1?token=abc", "k")
    assert p.public_url == "http://host:9000/v1"
    with pytest.raises(ProviderError):
        OpenAICompatibleProvider("x", "")


# ---------- guards ----------

def test_not_configured_is_blocked_and_logged(db, url, no_ai_env):
    s = Settings(app_env="test", database_url=url, ai_provider="none", **no_ai_env)
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", settings=s)
    assert e.value.code == "ai_not_configured" and e.value.status == 503
    assert db.get(AIRun, e.value.run_id).status == "blocked"


def test_pause_and_emergency_stop_block_requests(db, url, stub):
    c = client(url, stub)
    assert c.post("/api/v1/ai/pause", json={"active": True}, headers=ORIGIN).status_code == 422       # reason required
    r = c.post("/api/v1/ai/pause", json={"active": True, "reason": "Checking costs"}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["paused"]["active"] is True and r.json()["paused"]["changed_by"]["email"] == CEO[0]
    n = len(Stub.seen)
    t = c.post("/api/v1/ai/test", json={}, headers=ORIGIN)
    assert t.status_code == 409 and t.json()["detail"]["code"] == "ai_paused" and len(Stub.seen) == n   # nothing reached the provider
    db.expire_all()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "ai.paused")).details == {"reason": "Checking costs"}
    # everyone else is told (the viewer), not the CEO who paused it
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.type == "system.ai_paused")) == 1
    c.post("/api/v1/ai/pause", json={"active": False}, headers=ORIGIN)
    db.execute(update(SystemControl).values(emergency_stop=True, emergency_reason="test"))
    db.commit()
    t = c.post("/api/v1/ai/test", json={}, headers=ORIGIN)
    assert t.json()["detail"]["code"] == "emergency_stop_active" and len(Stub.seen) == n
    assert db.scalar(select(func.count()).select_from(AIRun).where(AIRun.status == "blocked")) == 2


def test_daily_limits(db, url, stub):
    s = settings(url, stub, ai_daily_request_limit=2)
    complete(db, MSG, purpose="t", settings=s)
    complete(db, MSG, purpose="t", settings=s)
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", settings=s)
    assert e.value.code == "ai_limit_reached" and e.value.status == 429
    assert usage_today(db, s) == {"requests": 2, "tokens": 104}
    s2 = settings(url, stub, ai_daily_token_limit=100)
    with pytest.raises(AIError) as e:
        complete(db, MSG, purpose="t", settings=s2)
    assert "token" in e.value.message


def test_log_survives_caller_rollback(db, url, stub):
    r = complete(db, MSG, purpose="t", settings=settings(url, stub))
    db.rollback()
    assert db.get(AIRun, r.run_id).status == "success"


# ---------- API ----------

def test_status_and_test_endpoint(url, stub, db):
    c = client(url, stub)
    s = c.get("/api/v1/ai/status").json()
    assert s["configured"] and s["provider"] == "freellmapi" and s["base_url"] == stub and s["model"] == "auto"
    assert s["key_configured"] is True and s["verified"] is False and s["usage_today"]["requests"] == 0
    assert "api_key" not in json.dumps(s)
    r = c.post("/api/v1/ai/test", json={}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and "PrimeBitWeb" in body["reply"] and body["total_tokens"] == 52 and body["model_used"] == "groq/llama-3.3-70b"
    s = c.get("/api/v1/ai/status").json()
    assert s["verified"] and s["last_success"]["model_used"] == "groq/llama-3.3-70b" and s["usage_today"]["requests"] == 1
    bad = c.post("/api/v1/ai/test", json={"model": "broken"}, headers=ORIGIN)
    assert bad.status_code == 502 and bad.json()["detail"]["code"] == "ai_provider_error" and bad.json()["detail"]["run_id"]
    assert c.get("/api/v1/ai/status").json()["last_failure"]["error_code"] == "ai_provider_error"
    db.expire_all()
    audits = [a.details["status"] for a in db.scalars(select(AuditLog).where(AuditLog.action == "ai.test").order_by(AuditLog.occurred_at))]
    assert audits[-2:] == ["success", "failed"]


def test_runs_list_and_detail(url, stub):
    c = client(url, stub)
    c.post("/api/v1/ai/test", json={}, headers=ORIGIN)
    c.post("/api/v1/ai/test", json={"model": "busy"}, headers=ORIGIN)
    page = c.get("/api/v1/ai/runs").json()
    assert page["total"] == 2 and [r["status"] for r in page["items"]] == ["error", "success"]
    assert page["items"][1]["requested_by"]["email"] == CEO[0] and "input_preview" not in page["items"][1]
    assert c.get("/api/v1/ai/runs", params={"status": "error"}).json()["total"] == 1
    assert c.get("/api/v1/ai/runs", params={"status": "nope"}).status_code == 422
    d = c.get(f"/api/v1/ai/runs/{page['items'][1]['id']}").json()
    assert d["input_preview"].startswith("Connection test") and "PrimeBitWeb" in d["output_preview"]
    assert c.get("/api/v1/ai/runs/not-a-uuid").status_code == 404


def test_permissions(url, stub):
    anon = client(url, stub, who=None)
    assert anon.get("/api/v1/ai/status").status_code == 401
    v = client(url, stub, who=VIEWER)
    for method, path in (("get", "/api/v1/ai/status"), ("get", "/api/v1/ai/runs"), ("get", "/api/v1/ai/models")):
        assert getattr(v, method)(path).status_code == 403
    assert v.post("/api/v1/ai/test", json={}, headers=ORIGIN).status_code == 403
    assert v.post("/api/v1/ai/pause", json={"active": True, "reason": "x"}, headers=ORIGIN).status_code == 403
    c = client(url, stub)
    assert c.post("/api/v1/ai/test", json={}, headers={"Origin": "https://evil.example"}).status_code == 403   # CSRF


def test_local_provider_ignores_system_proxy(db, url, stub, monkeypatch):
    """A proxy set for the whole computer must not catch requests to FreeLLMAPI on 127.0.0.1."""
    dead = f"http://127.0.0.1:{free_port()}"
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(k, dead)
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(k, raising=False)
    r = complete(db, MSG, purpose="t", settings=settings(url, stub))
    assert db.get(AIRun, r.run_id).status == "success"


@pytest.mark.parametrize("key,kind", [
    ("freellmapi-" + "0a" * 24, "unified"), ("fla_premium_licence", "licence"), ("gsk_groqkey123", "other"),
    ("freellmapi-cut", "short"), ('"freellmapi-' + "0a" * 24 + '"', "spaces"),
])
def test_status_says_what_kind_of_key_without_showing_it(url, stub, key, kind):
    c = client(url, stub)
    c.app.state.settings.ai_api_key = type(c.app.state.settings.ai_api_key)(key)
    r = c.get("/api/v1/ai/status")
    assert r.json()["key_kind"] == kind and key not in r.text


def test_cli_ai_test_prints_key_kind_not_key(url, stub, capsys):
    from app.cli import ai_test
    s = settings(url, stub)
    eng = create_engine(url)
    with Session(eng) as db:
        assert ai_test(db, s, None) == 0
        s.ai_api_key = type(s.ai_api_key)("gsk_groqkey123")
        assert ai_test(db, s, None) == 1
    eng.dispose()
    out = capsys.readouterr()
    text = out.out + out.err
    # the test key is shorter than a real one, so the check rightly says so (the request still works)
    assert "CHECK IT: starts with freellmapi- but the length is wrong" in text and "WRONG KEY: does not start with freellmapi-" in text
    assert "ai_auth_failed" in text and KEY not in text and "gsk_groqkey123" not in text
