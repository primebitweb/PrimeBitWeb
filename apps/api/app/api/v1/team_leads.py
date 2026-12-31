"""Team leaders (Phase 12.3).

  GET  /departments/{key}/team        the lead, the team, and the follow-up as it stands now (nothing changed)
  PUT  /departments/{key}/team        choose the lead; what the lead does by itself (auto_assign, auto_start)
  POST /departments/{key}/followup    run the lead's follow-up now (hand out; start if allowed) and return it
"""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.work import kick
from app.api.v1.clients import problem
from app.api.v1.task_outputs import _engine
from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.core.team_leads import followup, team
from app.models import Agent, Department

router = APIRouter(prefix="/departments", tags=["team leaders"])
READ = require_permission("tasks.read")
MANAGE = require_permission("departments.manage")
RUN = require_permission("tasks.manage")


def _dept(db: Session, key: str) -> Department:
    d = db.scalar(select(Department).where(Department.key == key))
    if d is None:
        raise problem(404, "department_not_found", "Department not found")
    return d


def _today(request: Request):
    s = request.app.state.settings
    return datetime.now(timezone.utc).astimezone(s.company_tz).date()


@router.get("/{key}/team", summary="The team leader, the team and its follow-up now")
def get_team(key: str, request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict[str, Any]:
    d = _dept(db, key)
    return followup(db, request.app.state.settings, d, apply=False, user=None, today=_today(request))


class TeamIn(BaseModel):
    lead_agent_id: uuid.UUID | None = None
    auto_assign: bool | None = None
    auto_start: bool | None = None


@router.put("/{key}/team", summary="Choose the team leader and what it does by itself")
def set_team(key: str, body: TeamIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    d = _dept(db, key)
    sent = body.model_fields_set
    changes: dict[str, list] = {}
    if "lead_agent_id" in sent:
        _, members = team(db, d)
        if body.lead_agent_id is not None and body.lead_agent_id not in {a.id for a in members}:
            raise problem(422, "invalid_head_agent", "The team leader must be an active AI employee of this department", "lead_agent_id")
        if body.lead_agent_id != d.head_agent_id:
            before = db.get(Agent, d.head_agent_id).key if d.head_agent_id and db.get(Agent, d.head_agent_id) else None
            after = db.get(Agent, body.lead_agent_id).key if body.lead_agent_id else None
            changes["team_leader"] = [before, after]
            d.head_agent_id = body.lead_agent_id
    for f in ("auto_assign", "auto_start"):
        v = getattr(body, f)
        if f in sent and v is not None and v != getattr(d, f):
            changes[f] = [getattr(d, f), v]
            setattr(d, f, v)
    if changes:
        audit.record(db, "department.team_updated", request=request, user=auth.user, entity_type="department", entity_id=d.id,
                     details={"key": d.key, "changes": changes})
    db.commit()
    return followup(db, request.app.state.settings, d, apply=False, user=None, today=_today(request))


@router.post("/{key}/followup", summary="Run the team leader's follow-up now")
def run_followup(key: str, request: Request, auth: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict[str, Any]:
    d = _dept(db, key)
    s = request.app.state.settings
    can_start = auth.can("agents.run")
    if d.auto_start and not can_start:
        raise problem(403, "permission_denied", "Starting AI work needs agents.run")
    r = followup(db, s, d, apply=True, user=auth.user, today=_today(request), request=request)
    audit.record(db, "department.followup", request=request, user=auth.user, entity_type="department", entity_id=d.id,
                 details={"key": d.key, "assigned": [x["code"] for x in r["assigned"]], "started": [x["code"] for x in r["started"]],
                          "overdue": r["overdue_count"], "waiting_review": r["waiting_review_count"]})
    db.commit()
    if r["started"]:
        kick(_engine(request), s)
    return r
