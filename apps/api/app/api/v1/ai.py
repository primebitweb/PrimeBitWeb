"""AI provider status, connection test, models, execution log and the global AI pause (Phase 6).

Status / usage / log: ai.read · Test and list models (sends requests to the provider): settings.manage ·
Pause / resume: agents.control. The API key is never returned: only whether one is set.
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.client import AIError, complete, set_ai_pause, usage_today
from app.ai.providers import ProviderError, build_provider, key_kind
from app.api.v1.clients import UserRef, problem, user_ref
from app.core import audit
from app.core.approvals import get_controls
from app.core.config import Settings
from app.core.deps import AuthContext, get_db, require_permission
from app.models import AI_RUN_STATUSES, Agent, AIRun, User

router = APIRouter(prefix="/ai", tags=["ai"])

READ = require_permission("ai.read")
TEST = require_permission("settings.manage")
CONTROL = require_permission("agents.control")


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


def ai_problem(e: AIError) -> HTTPException:
    detail: dict[str, Any] = {"code": e.code, "message": e.message}
    if e.run_id:
        detail["run_id"] = str(e.run_id)
    if e.retry_after is not None:
        detail["retry_after"] = e.retry_after
    return HTTPException(status_code=e.status, detail=detail)


# ---------- schemas ----------

class PauseState(BaseModel):
    active: bool
    reason: str | None
    changed_at: datetime | None
    changed_by: UserRef | None


class UsageToday(BaseModel):
    requests: int
    tokens: int
    request_limit: int
    token_limit: int


class RunSummary(BaseModel):
    at: datetime
    model_used: str | None = None
    latency_ms: int | None = None
    error_code: str | None = None
    error_message: str | None = None


class AIStatus(BaseModel):
    configured: bool
    provider: str
    base_url: str | None
    model: str | None
    key_configured: bool
    key_kind: str  # none / unified / licence / spaces / short / other / custom — never the key
    timeout_seconds: int
    max_output_tokens: int
    paused: PauseState
    emergency_stop: bool
    usage_today: UsageToday
    verified: bool
    last_success: RunSummary | None
    last_failure: RunSummary | None


class AgentRef(BaseModel):
    id: str
    key: str
    name: str


class RunItem(BaseModel):
    id: str
    purpose: str
    provider: str
    model: str | None
    model_used: str | None
    status: str
    error_code: str | None
    error_message: str | None
    http_status: int | None
    latency_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    usage_reported: bool
    structured: bool
    attempts: int
    requested_by: UserRef | None
    agent: AgentRef | None
    started_at: datetime
    finished_at: datetime | None


class RunDetail(RunItem):
    input_preview: str | None
    output_preview: str | None


class RunPage(BaseModel):
    items: list[RunItem]
    total: int
    limit: int
    offset: int


class TestBody(BaseModel):
    model: str | None = Field(None, max_length=150)


class TestResult(BaseModel):
    ok: bool
    run_id: str
    reply: str
    model_used: str | None
    latency_ms: int
    attempts: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None


class ConnectionCheck(BaseModel):
    """What the connection test asks the model to return (proves structured output works)."""

    ok: bool
    message: str = Field(min_length=1, max_length=400)


class ModelItem(BaseModel):
    id: str
    owned_by: str | None


class ModelList(BaseModel):
    models: list[ModelItem]
    current: str | None


class PauseBody(BaseModel):
    active: bool
    reason: str | None = Field(None, max_length=500)


# ---------- helpers ----------

def run_item(r: AIRun, users: dict[uuid.UUID, User], agents: dict[uuid.UUID, Agent], *, full: bool = False) -> dict[str, Any]:
    a = agents.get(r.agent_id) if r.agent_id else None
    d = dict(
        id=str(r.id), purpose=r.purpose, provider=r.provider, model=r.model, model_used=r.model_used, status=r.status,
        error_code=r.error_code, error_message=r.error_message, http_status=r.http_status, latency_ms=r.latency_ms,
        prompt_tokens=r.prompt_tokens, completion_tokens=r.completion_tokens, total_tokens=r.total_tokens,
        usage_reported=r.usage_reported, structured=r.structured, attempts=r.attempts,
        requested_by=user_ref(users.get(r.requested_by_user_id)) if r.requested_by_user_id else None,
        agent=AgentRef(id=str(a.id), key=a.key, name=a.name) if a else None,
        started_at=r.started_at, finished_at=r.finished_at,
    )
    if full:
        d.update(input_preview=r.input_preview, output_preview=r.output_preview)
    return d


def lookups(db: Session, runs: list[AIRun]) -> tuple[dict, dict]:
    uids = {r.requested_by_user_id for r in runs if r.requested_by_user_id}
    aids = {r.agent_id for r in runs if r.agent_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}
    agents = {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_(aids)))} if aids else {}
    return users, agents


def status_data(db: Session, s: Settings) -> dict[str, Any]:
    c = get_controls(db)
    used = usage_today(db, s)
    ok = db.scalar(select(AIRun).where(AIRun.status == "success").order_by(AIRun.started_at.desc()).limit(1))
    bad = db.scalar(select(AIRun).where(AIRun.status.in_(("error", "blocked"))).order_by(AIRun.started_at.desc()).limit(1))
    by = db.get(User, c.ai_pause_changed_by_user_id) if c.ai_pause_changed_by_user_id else None
    base_url = None
    if s.ai_provider != "none" and s.ai_base_url_effective:
        try:
            base_url = build_provider(s).public_url
        except ProviderError:
            base_url = None
    return {
        "configured": s.ai_provider != "none" and bool(s.ai_model_effective) and bool(base_url),
        "provider": s.ai_provider,
        "base_url": base_url,
        "model": s.ai_model_effective or None,
        "key_configured": bool(s.ai_api_key.get_secret_value()),
        "key_kind": key_kind(s.ai_provider, s.ai_api_key.get_secret_value()),
        "timeout_seconds": s.ai_timeout_seconds,
        "max_output_tokens": s.ai_max_output_tokens,
        "paused": {"active": c.ai_paused, "reason": c.ai_pause_reason, "changed_at": c.ai_pause_changed_at, "changed_by": user_ref(by)},
        "emergency_stop": c.emergency_stop,
        "usage_today": {**used, "request_limit": s.ai_daily_request_limit, "token_limit": s.ai_daily_token_limit},
        "verified": ok is not None,
        "last_success": {"at": ok.finished_at or ok.started_at, "model_used": ok.model_used, "latency_ms": ok.latency_ms} if ok else None,
        "last_failure": {"at": bad.finished_at or bad.started_at, "error_code": bad.error_code, "error_message": bad.error_message} if bad else None,
    }


# ---------- endpoints ----------

@router.get("/status", response_model=AIStatus, summary="Provider, model, pause, today's usage, last result (never the key)")
def get_status(_: AuthContext = Depends(READ), db: Session = Depends(get_db), s: Settings = Depends(app_settings)) -> dict:
    data = status_data(db, s)
    db.commit()  # get_controls may have created the controls row
    return data


@router.post("/test", response_model=TestResult, summary="Send a real request to the provider and check a structured answer")
def test_connection(body: TestBody, request: Request, auth: AuthContext = Depends(TEST), db: Session = Depends(get_db),
                    s: Settings = Depends(app_settings)) -> dict:
    messages = [
        {"role": "system", "content": "You are the AI engine of PrimeBitWeb AI Company OS. This is a connection test from its admin page."},
        {"role": "user", "content": "Connection test. Set ok to true and put one short, friendly sentence in Egyptian Arabic greeting the PrimeBitWeb team in message."},
    ]
    try:
        r = complete(db, messages, purpose="connection_test", user=auth.user, model=body.model or None, schema=ConnectionCheck, max_tokens=300, settings=s)
    except AIError as e:
        audit.record(db, "ai.test", request=request, user=auth.user, entity_type="ai_run", entity_id=e.run_id,
                     details={"status": "failed", "error_code": e.code})
        db.commit()
        raise ai_problem(e) from None
    data: ConnectionCheck = r.data  # type: ignore[assignment]
    audit.record(db, "ai.test", request=request, user=auth.user, entity_type="ai_run", entity_id=r.run_id,
                 details={"status": "success", "model_used": r.model_used, "latency_ms": r.latency_ms})
    db.commit()
    u = r.usage
    return {"ok": data.ok, "run_id": str(r.run_id), "reply": data.message, "model_used": r.model_used, "latency_ms": r.latency_ms,
            "attempts": r.attempts, "prompt_tokens": u.prompt_tokens if u else None, "completion_tokens": u.completion_tokens if u else None,
            "total_tokens": u.total_tokens if u else None}


@router.get("/models", response_model=ModelList, summary="Models the provider can serve now (asks the provider)")
def list_models(_: AuthContext = Depends(TEST), s: Settings = Depends(app_settings)) -> dict:
    try:
        models = build_provider(s).list_models(timeout=min(s.ai_timeout_seconds, 20))
    except ProviderError as e:
        raise ai_problem(AIError(e.code, e.message, retry_after=e.retry_after)) from None
    models.sort(key=lambda m: m["id"].lower())
    return {"models": models, "current": s.ai_model_effective or None}


@router.get("/runs", response_model=RunPage, summary="Execution log, newest first")
def list_runs(
    status: str | None = Query(None, description="one or more of " + ", ".join(AI_RUN_STATUSES)),
    purpose: str | None = Query(None, max_length=50),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    q = select(AIRun)
    if status:
        wanted = [x.strip() for x in status.split(",") if x.strip()]
        if any(x not in AI_RUN_STATUSES for x in wanted):
            raise problem(422, "invalid_status", "Unknown status", "status")
        q = q.where(AIRun.status.in_(wanted))
    if purpose:
        q = q.where(AIRun.purpose == purpose)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    runs = list(db.scalars(q.order_by(AIRun.started_at.desc(), AIRun.id.desc()).limit(limit).offset(offset)))
    users, agents = lookups(db, runs)
    return {"items": [run_item(r, users, agents) for r in runs], "total": total, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}", response_model=RunDetail, summary="One run with its input and output previews")
def get_run(run_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    try:
        rid = uuid.UUID(run_id)
    except ValueError:
        raise problem(404, "not_found", "Run not found") from None
    r = db.get(AIRun, rid)
    if r is None:
        raise problem(404, "not_found", "Run not found")
    users, agents = lookups(db, [r])
    return run_item(r, users, agents, full=True)


@router.post("/pause", response_model=AIStatus, summary="Pause the AI for everyone (with a reason) or resume it")
def pause(body: PauseBody, request: Request, auth: AuthContext = Depends(CONTROL), db: Session = Depends(get_db),
          s: Settings = Depends(app_settings)) -> dict:
    try:
        set_ai_pause(db, active=body.active, reason=body.reason, user=auth.user, request=request)
    except AIError as e:
        raise problem(e.status, e.code, e.message, "reason") from None
    db.commit()
    return status_data(db, s)

