"""Workflow definitions (Phase 8): the step types, their validation, templates and conditions.

A definition is a list of steps run in order. Step types:
- agent_task: give a task to an AI employee (a kind that employee does: daily_brief / weekly_report /
  question for the Executive Assistant, project_review / question for the Project Manager). The question
  can quote earlier steps, so one AI employee can build on another's work (collaboration).
- notify:     an in-app notification to the workflow's owner or to everyone with a permission.
- approval:   an approval checkpoint: creates an approval request and the run waits for the decision.
- announce:   after an approved checkpoint, share its exact content with the team inside the platform
              (through the approval guard, so it runs once, unchanged, and never during the emergency stop).

Templates: {{steps.<key>.<field>}} (e.g. {{steps.brief.summary}}; a list of priorities becomes lines),
{{today}}, {{workflow}}. Conditions (`when`) look at an earlier step's output.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from app.ai.policy import WORKFLOW_ACTIONS

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,48}$")
TEMPLATE_RE = re.compile(r"\{\{\s*([a-z_][a-z0-9_.]*)\s*\}\}")
# Retried later: the provider was down, busy or slow, or the platform was paused — no tokens were
# spent on an answer. NOT retried: a wrong or empty answer (`complete()` already asked once to fix it;
# asking again would spend tokens on the same mistake).
RETRYABLE = {"ai_timeout", "ai_rate_limited", "ai_provider_error", "ai_unreachable", "ai_bad_response",
             "agent_busy", "ai_paused", "emergency_stop_active", "interrupted"}
RETRY_DELAYS_SECONDS = (60, 300, 900)  # after the 1st, 2nd and 3rd failure


class Text(BaseModel):
    """A text in both languages; each person gets the one they use."""

    model_config = ConfigDict(extra="forbid")
    en: str = Field(min_length=1, max_length=2000)
    ar: str = Field(min_length=1, max_length=2000)

    def pick(self, lang: str) -> str:
        return self.ar if lang == "ar" else self.en


class When(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: str
    field: str
    op: Literal["not_empty", "empty", "gt", "eq"] = "not_empty"
    value: Any = None


class _Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    title: Text
    when: When | None = None
    retries: int = Field(0, ge=0, le=3)

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not KEY_RE.match(v):
            raise ValueError("step key: lowercase letters, digits and _ (start with a letter)")
        return v


class AgentTaskStep(_Step):
    type: Literal["agent_task"]
    agent: str
    kind: Literal["daily_brief", "weekly_report", "question", "project_review", "pipeline_review"]  # plans and lead strategies need a chosen project / lead
    question: str | None = Field(None, max_length=4000)
    retries: int = Field(2, ge=0, le=3)
    # False: work only from the question (which quotes earlier steps); company data is not read or
    # sent again — far fewer tokens for steps that build on another step's result.
    use_tools: bool = True

    @model_validator(mode="after")
    def _q(self) -> AgentTaskStep:
        if self.kind == "question" and not (self.question or "").strip():
            raise ValueError("a question step needs `question`")
        return self


class NotifyStep(_Step):
    type: Literal["notify"]
    to: str = "owner"   # "owner" or "permission:<key>"
    message: Text

    @field_validator("to")
    @classmethod
    def _to(cls, v: str) -> str:
        if v != "owner" and not re.match(r"^permission:[a-z]+\.[a-z_]+$", v):
            raise ValueError('`to` is "owner" or "permission:<key>"')
        return v


class ApprovalStep(_Step):
    type: Literal["approval"]
    action: str
    request_title: Text
    content: str = Field(min_length=1, max_length=4000)  # template
    expires_in_hours: int = Field(48, ge=1, le=720)

    @field_validator("action")
    @classmethod
    def _a(cls, v: str) -> str:
        if v not in WORKFLOW_ACTIONS:
            raise ValueError(f"an approval checkpoint can only be for: {', '.join(WORKFLOW_ACTIONS)}")
        return v


class AnnounceStep(_Step):
    type: Literal["announce"]
    approval_step: str


class FinanceCheckStep(_Step):
    """Phase 11.1, no AI: overdue invoices, invoices due soon, quotations about to expire or expired."""
    type: Literal["finance_check"]
    due_days: int = Field(3, ge=1, le=30)   # "due soon" / "expires soon" = within this many days


class MonthlyInvoicesStep(_Step):
    """Phase 11.1, no AI: draft this month's invoice for every plan billed last month (all lines monthly)."""
    type: Literal["monthly_invoices"]


class TeamLeadsStep(_Step):
    """Phase 12.3, no AI for the follow-up itself: each department's team leader hands out its tasks and reports
    (and, where the department allows it, starts outputs, which use the AI)."""
    type: Literal["team_leads"]


class LeadsReportStep(_Step):
    """Phase 13.3, no AI: the lead generation report for the last `days` days, in a few lines."""
    type: Literal["leads_report"]
    days: int = Field(7, ge=1, le=92)


Step = Annotated[AgentTaskStep | NotifyStep | ApprovalStep | AnnounceStep | FinanceCheckStep | MonthlyInvoicesStep | TeamLeadsStep | LeadsReportStep,
                 Field(discriminator="type")]
_steps = TypeAdapter(list[Step])


def parse_steps(raw: list[dict[str, Any]], *, agents: set[str] | None = None) -> list[Step]:
    """Validate a definition: types, unique keys, references only to earlier steps."""
    steps = _steps.validate_python(raw)
    if not steps:
        raise ValueError("a workflow needs at least one step")
    if len(steps) > 20:
        raise ValueError("at most 20 steps")
    seen: dict[str, Step] = {}
    for s in steps:
        if s.key in seen:
            raise ValueError(f"step key {s.key!r} is used twice")
        refs = set()
        if s.when:
            refs.add(s.when.step)
        for text in _texts(s):
            refs |= {m.split(".")[1] for m in TEMPLATE_RE.findall(text) if m.startswith("steps.") and m.count(".") >= 2}
        for r in refs:
            if r not in seen:
                raise ValueError(f"step {s.key!r} refers to {r!r}, which is not an earlier step")
        if isinstance(s, AnnounceStep):
            target = seen.get(s.approval_step)
            if not isinstance(target, ApprovalStep):
                raise ValueError(f"step {s.key!r}: approval_step must be an earlier approval step")
        if isinstance(s, AgentTaskStep) and agents is not None and s.agent not in agents:
            raise ValueError(f"step {s.key!r}: unknown AI employee {s.agent!r}")
        if isinstance(s, AgentTaskStep):
            from app.ai.runtime import PROFILES  # local: the runtime imports a lot; definitions stay light
            profile = PROFILES.get(s.agent)
            if profile is not None and s.kind not in profile.texts:
                raise ValueError(f"step {s.key!r}: {s.agent!r} does not do {s.kind!r} tasks")
        seen[s.key] = s
    return steps


def _texts(s: Step) -> list[str]:
    out = [s.title.en, s.title.ar]
    if isinstance(s, AgentTaskStep) and s.question:
        out.append(s.question)
    if isinstance(s, NotifyStep):
        out += [s.message.en, s.message.ar]
    if isinstance(s, ApprovalStep):
        out += [s.content, s.request_title.en, s.request_title.ar]
    return out


# ---------- templates and conditions ----------

def _get(outputs: dict[str, Any], path: str) -> Any:
    cur: Any = outputs
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _as_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        lines = []
        for x in v:
            if isinstance(x, dict):
                t = x.get("title") or x.get("decision") or ""
                ref = x.get("ref")
                lines.append(f"- {t}" + (f" ({ref})" if ref else ""))
            else:
                lines.append(f"- {x}")
        return "\n".join(lines)
    if isinstance(v, dict):
        return ", ".join(f"{k}: {x}" for k, x in v.items())
    return str(v)


def render(template: str, outputs: dict[str, Any], *, today: date, workflow: str) -> str:
    def sub(m: re.Match) -> str:
        name = m.group(1)
        if name == "today":
            return today.isoformat()
        if name == "workflow":
            return workflow
        if name.startswith("steps."):
            return _as_text(_get(outputs, name[len("steps."):]))
        return ""
    return TEMPLATE_RE.sub(sub, template).strip()


def condition_met(when: When | None, outputs: dict[str, Any]) -> bool:
    if when is None:
        return True
    v = _get(outputs, f"{when.step}.{when.field}")
    if when.op == "not_empty":
        return bool(v)
    if when.op == "empty":
        return not v
    if when.op == "gt":
        n = len(v) if isinstance(v, list) else v
        try:
            return float(n) > float(when.value)
        except (TypeError, ValueError):
            return False
    return v == when.value
