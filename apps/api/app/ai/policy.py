"""What an AI employee may be allowed to do.

These permissions are stored on each agent now and enforced by the agent runtime from
Phase 7. Actions in the "external" group ALWAYS need the CEO's approval, whatever is
granted here (master prompt section 8). Tools are listed only once they are implemented
(app/ai/tools.py); a test keeps the two lists equal.
"""

from pathlib import Path

from app.core.config import ROOT_DIR

AGENT_PERMISSIONS: list[dict] = [
    # read company data
    {"key": "company.read", "group": "read", "requires_approval": False},
    {"key": "audit.read", "group": "read", "requires_approval": False},
    {"key": "finance.read", "group": "read", "requires_approval": False},   # Phase 12.5: invoices, quotations, payments (no contact details)
    # prepare work (stays inside the platform as drafts)
    {"key": "drafts.create", "group": "prepare", "requires_approval": False},
    {"key": "research.public", "group": "prepare", "requires_approval": False},
    # external or irreversible actions: always need CEO approval
    {"key": "email.send", "group": "external", "requires_approval": True},
    {"key": "client.contact", "group": "external", "requires_approval": True},
    {"key": "social.publish", "group": "external", "requires_approval": True},
    {"key": "proposal.send", "group": "external", "requires_approval": True},
    {"key": "payment.make", "group": "external", "requires_approval": True},
    {"key": "website.modify", "group": "external", "requires_approval": True},
    {"key": "data.delete", "group": "external", "requires_approval": True},
]
PERMISSION_KEYS = {p["key"] for p in AGENT_PERMISSIONS}

# Actions only a workflow can ask for (Phase 8): inside the platform, still decided by a person.
WORKFLOW_ACTIONS = ["team.announce"]

# Actions that always go through the approval queue (Phase 5.7), and how risky each one is.
APPROVAL_ACTIONS = [p["key"] for p in AGENT_PERMISSIONS if p["requires_approval"]] + WORKFLOW_ACTIONS
ACTION_RISK = {
    "team.announce": "low",
    "email.send": "medium",
    "client.contact": "medium",
    "social.publish": "medium",
    "proposal.send": "medium",
    "payment.make": "high",
    "website.modify": "high",
    "data.delete": "high",
}
assert set(ACTION_RISK) == set(APPROVAL_ACTIONS), "every approval action needs a risk level"

# Tools with a real implementation (app/ai/tools.py). All read-only; each needs one agent permission.
TOOLS: list[dict] = [
    {"key": "tasks.overview", "permission": "company.read", "group": "read"},
    {"key": "projects.overview", "permission": "company.read", "group": "read"},
    {"key": "leads.overview", "permission": "company.read", "group": "read"},
    {"key": "approvals.overview", "permission": "company.read", "group": "read"},
    {"key": "clients.overview", "permission": "company.read", "group": "read"},
    {"key": "project.detail", "permission": "company.read", "group": "read"},
    {"key": "team.workload", "permission": "company.read", "group": "read"},
    {"key": "leads.pipeline", "permission": "company.read", "group": "read"},
    {"key": "lead.detail", "permission": "company.read", "group": "read"},
    {"key": "website.check", "permission": "research.public", "group": "read"},
    {"key": "site.audit", "permission": "research.public", "group": "read"},
    {"key": "services.catalog", "permission": "company.read", "group": "read"},
    {"key": "activity.recent", "permission": "audit.read", "group": "read"},
]
TOOL_KEYS = {t["key"] for t in TOOLS}

STATUSES = ("draft", "active", "paused", "disabled")

SHARED_RULES_FILE: Path = ROOT_DIR / "ai" / "prompts" / "_shared-rules.md"
SHARED_MARKER = "## Rules for every PrimeBitWeb AI employee"


def shared_rules() -> str:
    return SHARED_RULES_FILE.read_text(encoding="utf-8").strip()


def split_instructions(full: str | None) -> str:
    """The role-specific part of stored instructions (everything before the shared rules)."""
    if not full:
        return ""
    idx = full.find(SHARED_MARKER)
    return (full[:idx] if idx >= 0 else full).strip()


def compose_instructions(role: str) -> str:
    """Role instructions + the current shared rules. The shared rules cannot be removed,
    and a pasted copy of them in the role text is dropped so they never appear twice."""
    role = split_instructions(role)
    return f"{role}\n\n{shared_rules()}\n" if role else f"{shared_rules()}\n"
