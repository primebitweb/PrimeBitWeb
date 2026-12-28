"""The one way the platform asks the AI anything (Phase 6).

`complete()` does, in order:
1. refuse (and log as `blocked`) when no provider is configured, the emergency stop is on,
   the AI is paused, or today's request / token limit is reached;
2. log the run as `running` in its own transaction (it survives even if the caller rolls back);
3. call the provider with a timeout; for structured answers ask for JSON, validate it against a
   pydantic model and, if it does not fit, ask once more to correct it;
4. record the outcome: status, error code, latency, tokens (as reported), short previews.

The API key is never written anywhere: not in the log, the audit, errors or API answers.
Agents (Phase 7) must use this function, never the provider directly.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, TypeVar

from fastapi import Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.providers import ProviderError, ProviderReply, Usage, build_provider, redact
from app.core import audit
from app.core.config import Settings, get_settings
from app.models import Agent, AIRun, SystemControl, User

T = TypeVar("T", bound=BaseModel)

INPUT_PREVIEW = 500
OUTPUT_PREVIEW = 1000

# HTTP status our API answers with for each failure.
ERROR_STATUS = {
    "ai_not_configured": 503,
    "emergency_stop_active": 409,
    "ai_paused": 409,
    "ai_limit_reached": 429,
    "ai_auth_failed": 502,
    "ai_unreachable": 502,
    "ai_timeout": 504,
    "ai_rate_limited": 429,
    "ai_model_not_found": 502,
    "ai_bad_request": 502,
    "ai_provider_error": 502,
    "ai_bad_response": 502,
    "ai_empty_response": 502,
    "ai_invalid_output": 502,
    "reason_required": 422,
}


class AIError(Exception):
    def __init__(self, code: str, message: str, *, run_id: uuid.UUID | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.code, self.message, self.run_id, self.retry_after = code, message, run_id, retry_after
        self.status = ERROR_STATUS.get(code, 502)


@dataclass
class AIResult:
    run_id: uuid.UUID
    text: str
    data: BaseModel | None
    model_used: str | None
    usage: Usage | None
    latency_ms: int
    attempts: int


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _controls(db: Session) -> SystemControl | None:
    return db.get(SystemControl, 1)


def company_day_start(settings: Settings) -> datetime:
    local = datetime.now(settings.company_tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc)


def usage_today(db: Session, settings: Settings | None = None) -> dict[str, int]:
    """Requests that reached the provider today (success or error) and the tokens they reported."""
    settings = settings or get_settings()
    since = company_day_start(settings)
    row = db.execute(
        select(func.count(), func.coalesce(func.sum(AIRun.total_tokens), 0))
        .where(AIRun.started_at >= since, AIRun.status.in_(("success", "error", "running")))
    ).one()
    return {"requests": int(row[0]), "tokens": int(row[1])}


def _preview(text: str | None, limit: int, secret: str) -> str | None:
    if text is None:
        return None
    text = redact(text, secret)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class _RunLog:
    """Writes the run in its own session, so the log survives the caller's rollback."""

    def __init__(self, db: Session, **fields: Any):
        self.bind = db.get_bind()
        with Session(self.bind) as s:
            run = AIRun(**fields)
            s.add(run)
            s.commit()
            self.id = run.id

    def finish(self, **fields: Any) -> None:
        with Session(self.bind) as s:
            run = s.get(AIRun, self.id)
            for k, v in fields.items():
                setattr(run, k, v)
            run.finished_at = now_utc()
            s.commit()


def _blocked(db: Session, settings: Settings, code: str, message: str, *, purpose: str, model: str | None,
             user: User | None, agent: Agent | None, input_preview: str | None) -> AIError:
    log = _RunLog(db, purpose=purpose, provider=settings.ai_provider, model=model, status="running",
                  requested_by_user_id=user.id if user else None, agent_id=agent.id if agent else None,
                  input_preview=input_preview)
    log.finish(status="blocked", error_code=code, error_message=message[:500])
    return AIError(code, message, run_id=log.id)


JSON_INSTRUCTION = (
    "Answer with ONE JSON object only — no explanation, no markdown, no code fences. "
    "It must match this JSON schema:\n{schema}"
)


def _strip_titles(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _strip_titles(x) for k, x in v.items() if k != "title" or not isinstance(x, str)}
    if isinstance(v, list):
        return [_strip_titles(x) for x in v]
    return v


def schema_for_prompt(schema: type[BaseModel]) -> str:
    """The shortest faithful description of the expected JSON: a schema may give its own compact
    shape (`prompt_shape`); otherwise its JSON schema without titles or spaces. Fewer tokens per call."""
    shape = getattr(schema, "prompt_shape", None)
    if callable(shape):
        return shape()
    return json.dumps(_strip_titles(schema.model_json_schema()), ensure_ascii=False, separators=(",", ":"))


def _extract_json(text: str) -> Any:
    s = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, re.S | re.I)
    if fenced:
        s = fenced.group(1)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find("{"), s.rfind("}")
        if start != -1 and end > start:
            return json.loads(s[start : end + 1])
        raise


def _add_usage(total: Usage | None, part: Usage | None) -> Usage | None:
    if part is None:
        return total
    if total is None:
        return Usage(part.prompt_tokens, part.completion_tokens, part.total_tokens)

    def add(a: int | None, b: int | None) -> int | None:
        return None if a is None and b is None else (a or 0) + (b or 0)

    return Usage(add(total.prompt_tokens, part.prompt_tokens), add(total.completion_tokens, part.completion_tokens),
                 add(total.total_tokens, part.total_tokens))


def complete(
    db: Session,
    messages: list[dict[str, str]],
    *,
    purpose: str,
    user: User | None = None,
    agent: Agent | None = None,
    model: str | None = None,
    schema: type[T] | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
    timeout: float | None = None,
    settings: Settings | None = None,
    provider=None,
) -> AIResult:
    settings = settings or get_settings()
    secret = settings.ai_api_key.get_secret_value()
    model = model or (agent.model_name if agent is not None and agent.model_name else None) or settings.ai_model_effective or None
    last_user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
    input_preview = _preview(last_user, INPUT_PREVIEW, secret)
    common = {"purpose": purpose, "model": model, "user": user, "agent": agent, "input_preview": input_preview}

    if settings.ai_provider == "none":
        raise _blocked(db, settings, "ai_not_configured", "No AI provider is configured (AI_PROVIDER=none)", **common)
    if not model:
        raise _blocked(db, settings, "ai_not_configured", "No model is configured (AI_MODEL)", **common)
    c = _controls(db)
    if c is not None and c.emergency_stop:
        raise _blocked(db, settings, "emergency_stop_active", "The emergency stop is on; the AI is not used until it is turned off", **common)
    if c is not None and c.ai_paused:
        raise _blocked(db, settings, "ai_paused", "The AI is paused", **common)
    used = usage_today(db, settings)
    if settings.ai_daily_request_limit and used["requests"] >= settings.ai_daily_request_limit:
        raise _blocked(db, settings, "ai_limit_reached", f"Today's limit of {settings.ai_daily_request_limit} AI requests is reached", **common)
    if settings.ai_daily_token_limit and used["tokens"] >= settings.ai_daily_token_limit:
        raise _blocked(db, settings, "ai_limit_reached", f"Today's limit of {settings.ai_daily_token_limit} AI tokens is reached", **common)

    try:
        provider = provider or build_provider(settings)
    except ProviderError as e:
        raise _blocked(db, settings, e.code, e.message, **common) from None

    log = _RunLog(db, purpose=purpose, provider=settings.ai_provider, model=model, status="running", structured=schema is not None,
                  requested_by_user_id=user.id if user else None, agent_id=agent.id if agent else None, input_preview=input_preview)
    timeout = timeout or settings.ai_timeout_seconds
    max_tokens = max_tokens or settings.ai_max_output_tokens
    msgs = [dict(m) for m in messages]
    if schema is not None:
        instruction = JSON_INSTRUCTION.format(schema=schema_for_prompt(schema))
        if msgs and msgs[0].get("role") == "system":
            msgs[0]["content"] = f"{msgs[0]['content']}\n\n{instruction}"
        else:
            msgs.insert(0, {"role": "system", "content": instruction})

    started = time.monotonic()
    attempts = 0
    usage: Usage | None = None
    reply: ProviderReply | None = None
    json_mode = schema is not None

    def call(m: list[dict[str, str]]) -> ProviderReply:
        nonlocal attempts, usage, json_mode
        attempts += 1
        try:
            r = provider.chat(model=model, messages=m, max_tokens=max_tokens, temperature=temperature, json_mode=json_mode, timeout=timeout)
        except ProviderError as e:
            # Some upstream models do not accept response_format: ask again without it (the
            # instruction in the prompt still asks for JSON).
            if json_mode and e.code == "ai_bad_request":
                json_mode = False
                attempts += 1
                r = provider.chat(model=model, messages=m, max_tokens=max_tokens, temperature=temperature, json_mode=False, timeout=timeout)
            else:
                raise
        usage = _add_usage(usage, r.usage)
        return r

    def fail(code: str, message: str, *, http_status: int | None = None, retry_after: int | None = None, output: str | None = None) -> AIError:
        message = redact(message, secret)
        log.finish(status="error", error_code=code, error_message=message[:500], http_status=http_status,
                   latency_ms=int((time.monotonic() - started) * 1000), attempts=max(attempts, 1),
                   model_used=reply.model if reply else None, output_preview=_preview(output, OUTPUT_PREVIEW, secret),
                   **_usage_fields(usage))
        return AIError(code, message, run_id=log.id, retry_after=retry_after)

    try:
        reply = call(msgs)
        data: BaseModel | None = None
        if schema is not None:
            try:
                data = schema.model_validate(_extract_json(reply.text))
            except (json.JSONDecodeError, ValidationError, ValueError) as first_error:
                problem = str(first_error).splitlines()[0][:300]
                retry = msgs + [
                    {"role": "assistant", "content": reply.text},
                    {"role": "user", "content": f"That answer did not match the schema ({problem}). Answer again with only the corrected JSON object."},
                ]
                reply = call(retry)
                try:
                    data = schema.model_validate(_extract_json(reply.text))
                except (json.JSONDecodeError, ValidationError, ValueError) as second_error:
                    raise fail("ai_invalid_output", f"The AI answer did not match the expected format: {str(second_error).splitlines()[0][:200]}",
                               http_status=reply.http_status, output=reply.text) from None
    except ProviderError as e:
        raise fail(e.code, e.message, http_status=e.http_status, retry_after=e.retry_after) from None
    except AIError:
        raise
    except Exception as e:  # anything unexpected is still logged, never left "running"
        raise fail("ai_provider_error", f"Unexpected error: {type(e).__name__}") from None

    latency = int((time.monotonic() - started) * 1000)
    log.finish(status="success", http_status=reply.http_status, latency_ms=latency, attempts=attempts, model_used=reply.model,
               output_preview=_preview(reply.text, OUTPUT_PREVIEW, secret), **_usage_fields(usage))
    return AIResult(run_id=log.id, text=reply.text, data=data, model_used=reply.model, usage=usage, latency_ms=latency, attempts=attempts)


def _usage_fields(usage: Usage | None) -> dict[str, Any]:
    if usage is None:
        return {"usage_reported": False}
    return {"usage_reported": True, "prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens}


# ---------- global AI pause ----------

def set_ai_pause(db: Session, *, active: bool, reason: str | None, user: User, request: Request | None = None) -> SystemControl:
    from app.core.approvals import get_controls  # creates the row if missing
    from app.core.notify import notify

    c = get_controls(db)
    reason = (reason or "").strip() or None
    if active and not reason:
        raise AIError("reason_required", "Write why you are pausing the AI")
    if c.ai_paused == active:
        return c
    previous = c.ai_pause_reason
    c.ai_paused = active
    c.ai_pause_reason = reason if active else None
    c.ai_pause_changed_at = now_utc()
    c.ai_pause_changed_by_user_id = user.id
    audit.record(db, "ai.paused" if active else "ai.resumed", request=request, user=user, entity_type="system",
                 details={"reason": reason} if active else {"previous_reason": previous})
    everyone = db.scalars(select(User).where(User.is_active.is_(True)))
    notify(db, everyone, "system.ai_paused" if active else "system.ai_resumed",
           title="AI paused" if active else "AI resumed", body=reason,
           params={"reason": reason, "by": user.full_name} if active else {"by": user.full_name}, link="/ai", actor=user)
    return c
