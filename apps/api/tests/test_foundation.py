"""Phase 1 tests: startup, health, database check, CORS, request id, error handling.

The "database up" test needs a reachable PostgreSQL at DATABASE_URL; it is skipped
(not passed) when none is reachable.
"""

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import check_database
from app.main import create_app

DB_URL = os.environ.get("DATABASE_URL", Settings().database_url)
DOWN_URL = "postgresql+psycopg://postgres:not-a-real-secret@127.0.0.1:1/none"


def make_client(**overrides) -> TestClient:
    return TestClient(create_app(Settings(app_env="test", **overrides)), raise_server_exceptions=False)


def db_reachable() -> bool:
    return check_database(DB_URL, 3)[0]


def test_root_info():
    r = make_client().get("/")
    assert r.status_code == 200
    assert r.json()["health"] == "/api/v1/health"


def test_only_real_routes_are_exposed():
    paths = set(make_client().get("/api/openapi.json").json()["paths"])
    assert paths == {  # no placeholders, no /v1/v1
        "/", "/api/v1/health", "/api/v1/system/overview",
        "/api/v1/auth/login", "/api/v1/auth/logout", "/api/v1/auth/me", "/api/v1/audit-logs",
        "/api/v1/auth/change-password", "/api/v1/dashboard/summary",
        "/api/v1/departments", "/api/v1/departments/{key}", "/api/v1/users",
        "/api/v1/agents", "/api/v1/agents/catalog", "/api/v1/agents/{key}",
        "/api/v1/clients", "/api/v1/clients/{client_id}",
        "/api/v1/services", "/api/v1/services/{service_id}",
        "/api/v1/quotations", "/api/v1/quotations/{quotation_id}", "/api/v1/quotations/{quotation_id}/status",
        "/api/v1/quotations/{quotation_id}/duplicate", "/api/v1/quotations/from-task",
        "/api/v1/invoices", "/api/v1/invoices/{invoice_id}", "/api/v1/invoices/from-quotation", "/api/v1/invoices/{invoice_id}/issue",
        "/api/v1/invoices/{invoice_id}/cancel", "/api/v1/invoices/{invoice_id}/duplicate", "/api/v1/invoices/{invoice_id}/payments",
        "/api/v1/invoices/{invoice_id}/payments/{payment_id}", "/api/v1/reports/finance", "/api/v1/email/status", "/api/v1/email/test", "/api/v1/quotations/{quotation_id}/email-draft",
        "/api/v1/quotations/{quotation_id}/email", "/api/v1/invoices/{invoice_id}/email-draft", "/api/v1/invoices/{invoice_id}/email",
        "/api/v1/intake/ping", "/api/v1/intake/website", "/api/v1/online/status",
        "/api/v1/leads/{lead_id}/findings", "/api/v1/leads/{lead_id}/findings/{finding_id}", "/api/v1/leads/{lead_id}/score",
        "/api/v1/leads/{lead_id}/merge", "/api/v1/do-not-contact", "/api/v1/do-not-contact/{dnc_id}",
        "/api/v1/leads/{lead_id}/analyze", "/api/v1/leads/{lead_id}/findings/from-research",
        "/api/v1/tasks/{task_id}/outputs", "/api/v1/tasks/{task_id}/agent", "/api/v1/tasks/{task_id}/outputs/{output_id}/review",
        "/api/v1/tasks/handout-overdue", "/api/v1/departments/{key}/team", "/api/v1/departments/{key}/followup",
        "/api/v1/task-stage-templates", "/api/v1/tasks/{task_id}/stages", "/api/v1/tasks/{task_id}/stages/skip",
        "/api/v1/lead-campaigns", "/api/v1/lead-campaigns/options", "/api/v1/lead-campaigns/{cid}", "/api/v1/lead-campaigns/{cid}/scan",
        "/api/v1/lead-campaigns/{cid}/preview", "/api/v1/lead-campaigns/{cid}/import",
        "/api/v1/messages", "/api/v1/messages/{mid}", "/api/v1/messages/bulk", "/api/v1/messages/{mid}/send", "/api/v1/messages/{mid}/reject", "/api/v1/messages/{mid}/whatsapp-sent", "/api/v1/inbox", "/api/v1/inbox/status", "/api/v1/inbox/check",
        "/api/v1/agents/{key}/messaging", "/api/v1/agents/{key}/follow-ups", "/api/v1/reports/leads",
        "/api/v1/push/config", "/api/v1/push/subscriptions", "/api/v1/push/unsubscribe", "/api/v1/push/subscriptions/{sub_id}", "/api/v1/push/test",
        "/api/v1/leads", "/api/v1/leads/summary", "/api/v1/leads/{lead_id}", "/api/v1/leads/{lead_id}/activities",
        "/api/v1/leads/{lead_id}/activities/{activity_id}", "/api/v1/leads/{lead_id}/convert",
        "/api/v1/projects", "/api/v1/projects/summary", "/api/v1/projects/{project_id}", "/api/v1/projects/{project_id}/milestones",
        "/api/v1/projects/{project_id}/milestones/{milestone_id}",
        "/api/v1/tasks", "/api/v1/tasks/summary", "/api/v1/tasks/{task_id}",
        "/api/v1/approvals", "/api/v1/approvals/catalog", "/api/v1/approvals/summary", "/api/v1/approvals/{approval_id}",
        "/api/v1/approvals/{approval_id}/approve", "/api/v1/approvals/{approval_id}/reject", "/api/v1/approvals/{approval_id}/cancel",
        "/api/v1/notifications", "/api/v1/notifications/unread", "/api/v1/notifications/read-all",
        "/api/v1/notifications/{notification_id}/read", "/api/v1/notifications/{notification_id}/unread",
        "/api/v1/ai/status", "/api/v1/ai/test", "/api/v1/ai/models", "/api/v1/ai/runs", "/api/v1/ai/runs/{run_id}", "/api/v1/ai/pause",
        "/api/v1/agents/{key}/runtime", "/api/v1/agents/{key}/tasks", "/api/v1/agents/{key}/tasks/{task_id}",
        "/api/v1/agents/{key}/tasks/{task_id}/apply-plan",
        "/api/v1/agents/{key}/defaults", "/api/v1/agents/{key}/restore-defaults",
        "/api/v1/agents/{key}/memory", "/api/v1/agents/{key}/memory/{memory_id}",
        "/api/v1/workflows", "/api/v1/workflows/engine", "/api/v1/workflows/runs", "/api/v1/workflows/runs/{run_id}",
        "/api/v1/workflows/runs/{run_id}/cancel", "/api/v1/workflows/runs/{run_id}/retry",
        "/api/v1/workflows/{key}", "/api/v1/workflows/{key}/run",
        "/api/v1/system/emergency-stop",
    }


@pytest.mark.skipif(not db_reachable(), reason="PostgreSQL not reachable at DATABASE_URL")
def test_health_with_database_up():
    r = make_client(database_url=DB_URL).get("/api/v1/health")
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "ok"
    assert body["database"] == {"status": "ok", "error": None}
    assert body["environment"] == "test"


def test_health_with_database_down_does_not_crash_or_leak():
    r = make_client(database_url=DOWN_URL, db_connect_timeout=1).get("/api/v1/health")
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "degraded"
    assert body["database"]["status"] == "unavailable"
    assert "not-a-real-secret" not in r.text and "postgresql" not in r.text


def test_malformed_database_url_reports_unavailable():
    r = make_client(database_url="not a url").get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["database"]["status"] == "unavailable"


def test_password_hidden_in_safe_url():
    s = Settings(database_url="postgresql+psycopg://u:topsecret@localhost:5432/db")
    assert "topsecret" not in s.database_url_safe


def test_cors_allows_frontend_origin():
    r = make_client().options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_cors_rejects_unknown_origin():
    r = make_client().get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_origins_from_comma_separated_env(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test/")
    assert Settings().cors_origins == ["http://a.test", "http://b.test"]


def test_request_id_header():
    c = make_client()
    assert c.get("/").headers.get("x-request-id")
    assert c.get("/", headers={"X-Request-ID": "abc123"}).headers["x-request-id"] == "abc123"


def test_unhandled_error_returns_safe_json():
    app = create_app(Settings(app_env="test"))

    @app.get("/boom")
    async def boom():
        raise RuntimeError("secret internals")

    r = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "secret internals" not in r.text


def test_unknown_route_404():
    assert make_client().get("/api/v1/no-such-module").status_code == 404


def test_overview_requires_sign_in():
    assert make_client().get("/api/v1/system/overview").status_code == 401


def test_signed_in_request_with_database_down_returns_503_without_leak():
    c = make_client(database_url=DOWN_URL, db_connect_timeout=1)
    c.cookies.set("pbw_session", "some-token")
    r = c.get("/api/v1/auth/me")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "database_unavailable"
    assert "not-a-real-secret" not in r.text


def test_env_example_loads_and_empty_secure_flag_means_auto(monkeypatch):
    from app.core.config import ROOT_DIR

    s = Settings(_env_file=ROOT_DIR / ".env.example")
    assert s.session_ttl_hours == 12 and s.login_max_attempts == 5 and s.cookie_secure is False
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "")
    assert Settings(app_env="production").cookie_secure is True
