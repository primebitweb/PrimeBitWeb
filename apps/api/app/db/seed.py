"""Seed data: departments, permissions, roles and the first five AI employees.

Idempotent and non-destructive: rows are matched by `key`; missing rows are inserted,
existing rows are left exactly as they are (so later edits made in the app are kept).
Source files:
  database/seeds/departments.json, database/seeds/roles.json,
  ai/employees/employees.json (+ ai/prompts/*.md for system instructions)
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import inspect, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR
from app.models import Agent, AuditLog, Department, Permission, Role, role_permissions

SEEDS = ROOT_DIR / "database" / "seeds"
AI_DIR = ROOT_DIR / "ai"


@dataclass
class SeedResult:
    inserted: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.inserted.values())


def _load(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def build_instructions(relative_path: str) -> str:
    """Role prompt + shared rules, so every employee gets the same safety rules."""
    from app.ai.policy import compose_instructions

    return compose_instructions((ROOT_DIR / relative_path).read_text(encoding="utf-8"))


def _insert_missing(session: Session, model, rows: list[dict]) -> int:
    if not rows:
        return 0
    result = session.execute(
        insert(model).values(rows).on_conflict_do_nothing(index_elements=["key"]).returning(model.key)
    )
    return len(result.all())


def _seed_workflows(session: Session, agent_keys: set[str]) -> int:
    from app.models import Workflow
    from app.workflows.definitions import parse_steps

    agent_keys = agent_keys | set(session.scalars(select(Agent.key)))
    rows = []
    for w in _load(AI_DIR / "workflows" / "workflows.json"):
        parse_steps(w["steps"], agents=agent_keys)  # a broken definition stops db-init with a clear message
        rows.append({
            "key": w["key"], "name": w["name"], "name_ar": w.get("name_ar"), "description": w.get("description"),
            "description_ar": w.get("description_ar"), "steps": w["steps"], "trigger": w.get("trigger", "manual"),
            "trigger_time": w.get("trigger_time"), "trigger_weekday": w.get("trigger_weekday"), "trigger_monthday": w.get("trigger_monthday"), "enabled": False, "built_in": True,
        })
    return _insert_missing(session, Workflow, rows)


# Phase 12.3: the default team leader of each department (only where none is set and the employee works there)
DEFAULT_LEADERS = {"executive": "executive-assistant", "sales": "sales-manager", "operations": "project-manager",
                   "engineering": "wordpress-developer",
                   # Phase 12.5: the first employee of each department leads it (a draft employee leads nobody until activated)
                   "marketing": "marketing-specialist", "support": "support-specialist", "finance-hr-admin": "finance-admin"}


def _default_team_leaders(session: Session) -> int:
    """Only touches the two columns it needs, so it also runs while an older schema is being seeded."""
    session.flush()
    cols = {c["name"] for c in inspect(session.connection()).get_columns("departments")}
    if "head_agent_id" not in cols:
        return 0
    n = 0
    for dept_key, agent_key in DEFAULT_LEADERS.items():
        d = session.execute(select(Department.id, Department.head_agent_id).where(Department.key == dept_key)).first()
        a = session.execute(select(Agent.id, Agent.department_id).where(Agent.key == agent_key)).first()
        if d is not None and a is not None and d.head_agent_id is None and a.department_id == d.id:
            session.execute(update(Department).where(Department.id == d.id).values(head_agent_id=a.id))
            n += 1
    return n


def seed(session: Session) -> SeedResult:
    res = SeedResult()

    departments = _load(SEEDS / "departments.json")
    res.inserted["departments"] = _insert_missing(session, Department, departments)

    catalog = _load(SEEDS / "roles.json")
    res.inserted["permissions"] = _insert_missing(session, Permission, catalog["permissions"])
    res.inserted["roles"] = _insert_missing(
        session, Role, [{k: r[k] for k in ("key", "name", "description", "is_system")} for r in catalog["roles"]]
    )

    perm_ids = dict(session.execute(select(Permission.key, Permission.id)).all())
    role_ids = dict(session.execute(select(Role.key, Role.id)).all())
    links = []
    for r in catalog["roles"]:
        keys = list(perm_ids) if r["permissions"] == "*" else r["permissions"]
        unknown = set(keys) - set(perm_ids)
        if unknown:
            raise ValueError(f"Role {r['key']} references unknown permissions: {sorted(unknown)}")
        links += [{"role_id": role_ids[r["key"]], "permission_id": perm_ids[k]} for k in keys]
    res.inserted["role_permissions"] = len(
        session.execute(insert(role_permissions).values(links).on_conflict_do_nothing().returning(role_permissions.c.role_id)).all()
    ) if links else 0

    dept_ids = dict(session.execute(select(Department.key, Department.id)).all())
    agents = []
    for e in _load(AI_DIR / "employees" / "employees.json"):
        if e["department"] not in dept_ids:
            raise ValueError(f"Employee {e['key']} references unknown department {e['department']}")
        agents.append(
            {
                "key": e["key"],
                "name": e["name"],
                "name_ar": e.get("name_ar"),
                "job_title": e["job_title"],
                "job_title_ar": e.get("job_title_ar"),
                "department_id": dept_ids[e["department"]],
                "avatar_initials": e["avatar_initials"],
                "description": e["description"],
                "responsibilities": e["responsibilities"],
                "system_instructions": build_instructions(e["instructions"]),
                # The company model (AI_MODEL) is used unless one is set on the employee. Tools and
                # permissions only for employees whose runtime exists (Phase 7: the Executive Assistant).
                "model_provider": None,
                "model_name": None,
                "tools": e.get("tools", []),
                "permissions": e.get("permissions", []),
                "memory_config": e.get("memory_config", {"enabled": False}),
                "status": "draft",
            }
        )
    res.inserted["agents"] = _insert_missing(session, Agent, agents)
    res.inserted["team_leaders"] = _default_team_leaders(session)

    # Built-in workflows (Phase 8): inserted once and switched off; the CEO turns them on.
    # db-init upgrades the schema before seeding; on an older schema there is nothing to insert yet.
    if inspect(session.connection()).has_table("workflows"):
        res.inserted["workflows"] = _seed_workflows(session, {a["key"] for a in agents})

    if res.total:
        session.add(
            AuditLog(
                actor_type="system",
                actor_label="database seed",
                action="database.seed",
                details={"inserted": res.inserted},
            )
        )
    return res
