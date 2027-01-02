"""API v1 router.

Only endpoints backed by real data are exposed. Business modules (departments,
AI employees, projects, ...) get their endpoints in Phase 5, one module at a time.
"""

from fastapi import APIRouter

from app.api.v1 import inbox, agent_tasks, agents, ai, document_email, email, intake, lead_research, push, task_outputs, task_stages, team_leads, lead_campaigns, messages, invoices, quotations, reports, services, workflows, approvals, audit_logs, auth, clients, dashboard, departments, health, leads, notifications, projects, system, tasks, users

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(audit_logs.router)
api_router.include_router(dashboard.router)
api_router.include_router(team_leads.router)
api_router.include_router(departments.router)
api_router.include_router(agents.router)
api_router.include_router(clients.router)
api_router.include_router(leads.router)
api_router.include_router(lead_research.router)
api_router.include_router(projects.router)
api_router.include_router(lead_campaigns.router)
api_router.include_router(messages.router)
api_router.include_router(inbox.router)
api_router.include_router(task_outputs.router)
api_router.include_router(task_stages.router)
api_router.include_router(tasks.router)
api_router.include_router(approvals.router)
api_router.include_router(notifications.router)
api_router.include_router(ai.router)
api_router.include_router(agent_tasks.router)
api_router.include_router(services.router)
api_router.include_router(quotations.router)
api_router.include_router(invoices.router)
api_router.include_router(reports.router)
api_router.include_router(email.router)
api_router.include_router(document_email.router)
api_router.include_router(workflows.router)
api_router.include_router(users.router)
api_router.include_router(intake.router)
api_router.include_router(intake.status_router)
api_router.include_router(push.router)
