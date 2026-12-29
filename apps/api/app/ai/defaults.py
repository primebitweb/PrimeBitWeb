"""Default tools, permissions and memory of the AI employees (ai/employees/employees.json).

A migration fills an employee's defaults only when nobody had changed it yet, so an employee edited
earlier can miss them. These helpers compare an employee with its defaults and restore them — from
the employee's page (POST /agents/{key}/restore-defaults) or from the command line (agents-defaults).
Restoring changes only tools, permissions and memory: status, model and instructions are kept.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.models import Agent


@lru_cache(maxsize=1)
def employee_defaults() -> dict[str, dict[str, Any]]:
    from app.db.seed import AI_DIR, _load

    out = {}
    for e in _load(AI_DIR / "employees" / "employees.json"):
        out[e["key"]] = {"tools": list(e.get("tools", [])), "permissions": list(e.get("permissions", [])),
                         "memory_config": dict(e.get("memory_config") or {})}
    return out


def compare(agent: Agent) -> dict[str, Any] | None:
    """The differences from the defaults, or None if this employee has no defaults (one the CEO created)."""
    want = employee_defaults().get(agent.key)
    if want is None:
        return None
    tools, perms, memory = agent.tools or [], agent.permissions or [], agent.memory_config or {}
    diff = {
        "tools_missing": [t for t in want["tools"] if t not in tools],
        "tools_extra": [t for t in tools if t not in want["tools"]],
        "permissions_missing": [p for p in want["permissions"] if p not in perms],
        "permissions_extra": [p for p in perms if p not in want["permissions"]],
        "memory_differs": bool(want["memory_config"]) and memory != want["memory_config"],
    }
    return {"defaults": want, "matches": not any(diff.values()), **diff}


def describe(d: dict[str, Any], memory: dict | None = None) -> list[str]:
    lines = []
    for field in ("tools", "permissions"):
        if d[f"{field}_missing"]:
            lines.append(f"{field} missing: {', '.join(d[f'{field}_missing'])}")
        if d[f"{field}_extra"]:
            lines.append(f"{field} extra: {', '.join(d[f'{field}_extra'])}")
    if d["memory_differs"]:
        lines.append(f"memory: {memory or 'off'} -> {d['defaults']['memory_config']}")
    return lines


def restore(agent: Agent) -> dict[str, Any] | None:
    """Put the default tools, permissions and memory back. Returns what differed (None: no defaults)."""
    d = compare(agent)
    if d is None or d["matches"]:
        return d
    want = d["defaults"]
    agent.tools, agent.permissions = list(want["tools"]), list(want["permissions"])
    if want["memory_config"]:
        agent.memory_config = dict(want["memory_config"])
    return d
