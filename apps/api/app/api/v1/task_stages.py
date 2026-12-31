"""Handoffs between departments (Phase 12.4).

  GET    /task-stage-templates        the stage templates (and whether each department has someone to do its part)
  GET    /tasks/{id}/stages           the task's stages
  PUT    /tasks/{id}/stages           give the task a template's stages; the first department starts        tasks.manage
  POST   /tasks/{id}/stages/skip      skip the current stage; the next department takes the task             tasks.manage
  DELETE /tasks/{id}/stages           remove the stages (outputs are kept)                                   tasks.manage

Approving the current stage's output (POST /tasks/{id}/outputs/{oid}/review) is what normally moves the task on.
"start" asks the next AI employee for its output at once (uses the AI) and needs agents.run.
"""

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.work import available_agents, kick
from app.api.v1.clients import problem
from app.api.v1.task_outputs import _engine, _open_output, outputs_view, queue_output
from app.api.v1.tasks import get_or_404
from app.core import stages as stg
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Agent, Task

router = APIRouter(tags=["tasks: stages"])
READ = require_permission("tasks.read")
MANAGE = require_permission("tasks.manage")


def _fail(e: stg.StageError):
    p = problem(e.status, e.code, e.message, e.extra.get("field"))
    if "department" in e.extra and isinstance(p.detail, dict):
        p.detail["department"] = e.extra["department"]
    return p


def _start(db: Session, t: Task, request: Request, auth: AuthContext) -> bool:
    """Ask the stage's AI employee for its output now (uses the AI)."""
    if not auth.can("agents.run"):
        raise problem(403, "forbidden", "You may not start AI employees")
    s = request.app.state.settings
    if s.ai_provider == "none" or t.assignee_agent_id is None or _open_output(db, t) is not None:
        return False
    agent = db.get(Agent, t.assignee_agent_id)
    if agent is None or agent.key not in available_agents(db):
        return False
    queue_output(db, t, agent, auth.user, None, request)
    return True


@router.get("/task-stage-templates", summary="The stage templates")
def list_templates(_: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return stg.template_list(db)


@router.get("/tasks/{task_id}/stages", summary="The task's stages")
def get_stages(task_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict[str, Any] | None:
    return stg.view(db, get_or_404(db, task_id))


class StagesIn(BaseModel):
    template: str = Field(min_length=1, max_length=50)
    start: bool = False      # the first AI employee starts at once (uses AI)


@router.put("/tasks/{task_id}/stages", summary="Give the task a template's stages; the first department starts")
def set_stages(task_id: str, body: StagesIn, request: Request, auth: AuthContext = Depends(MANAGE),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    t = get_or_404(db, task_id)
    if body.start and not auth.can("agents.run"):
        raise problem(403, "forbidden", "You may not start AI employees")
    try:
        stg.set_stages(db, t, body.template, user=auth.user, request=request)
    except stg.StageError as e:
        db.rollback()
        raise _fail(e) from None
    started = _start(db, t, request, auth) if body.start else False
    db.commit()
    if started:
        kick(_engine(request), request.app.state.settings)
    return outputs_view(db, t)


class SkipIn(BaseModel):
    start: bool = False


@router.post("/tasks/{task_id}/stages/skip", summary="Skip the current stage; the next department takes the task")
def skip_stage(task_id: str, body: SkipIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    t = get_or_404(db, task_id)
    if body.start and not auth.can("agents.run"):
        raise problem(403, "forbidden", "You may not start AI employees")
    if _open_output(db, t) is not None:
        raise problem(409, "output_in_progress", "Wait for the current output first")
    try:
        _, nxt = stg.finish_active(db, t, "skipped", user=auth.user, request=request)
    except stg.StageError as e:
        db.rollback()
        raise _fail(e) from None
    started = _start(db, t, request, auth) if body.start and nxt is not None else False
    db.commit()
    if started:
        kick(_engine(request), request.app.state.settings)
    return outputs_view(db, t)


@router.delete("/tasks/{task_id}/stages", summary="Remove the task's stages (its outputs are kept)")
def remove_stages(task_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    t = get_or_404(db, task_id)
    try:
        stg.remove_stages(db, t, user=auth.user, request=request)
    except stg.StageError as e:
        db.rollback()
        raise _fail(e) from None
    db.commit()
    return outputs_view(db, t)
