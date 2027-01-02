"""All ORM models. Importing this package registers every table on Base.metadata."""

from app.models.activity import AuditLog, Notification
from app.models.workflows import ACTIVE_RUN_STATUSES, RUN_STATUSES, STEP_STATUSES, TRIGGERS, Workflow, WorkflowRun, WorkflowRunStep
from app.models.ai import AGENT_TASK_KINDS, AGENT_TASK_STATUSES, PROJECT_TASK_KINDS, AI_RUN_STATUSES, MEMORY_KINDS, AgentMemory, AgentTask, AIRun
from app.models.base import Base
from app.models.clients import CLIENT_LANGUAGES, CLIENT_SOURCES, CLIENT_STATUSES, Client
from app.models.leads import ACTIVITY_KINDS, CLOSED_STAGES, LEAD_CURRENCIES, LEAD_STAGES, OPEN_STAGES, DoNotContact, Lead, LeadActivity, LeadCampaign, LeadFinding
from app.models.projects import ACTIVE_PROJECT_STATUSES, PROJECT_PRIORITIES, PROJECT_STATUSES, PROJECT_TYPES, Project, ProjectMilestone
from app.models.services import PRICING_TYPES, SERVICE_CATEGORIES, SERVICE_CURRENCIES, Service, ServicePrice
from app.models.quotations import DISCOUNT_TYPES, QUOTATION_STATUSES, Quotation, QuotationItem
from app.models.email import EMAIL_STATUSES, EmailMessage
from app.models.push import PushSubscription
from app.models.messages import INBOUND_KINDS, MESSAGE_KINDS, MESSAGE_STATUSES, InboundEmail, OutboundMessage
from app.models.invoices import INVOICE_STATUSES, PAYMENT_METHODS, Invoice, InvoiceItem, Payment
from app.models.tasks import OPEN_TASK_STATUSES, OUTPUT_STATUSES, STAGE_STATUSES, TASK_STATUSES, Task, TaskOutput, TaskStage
from app.models.approvals import APPROVAL_STATUSES, RELATED_TYPES, ApprovalRequest, SystemControl
from app.models.identity import Permission, Role, User, UserSession, role_permissions, user_roles
from app.models.organization import AGENT_STATUSES, Agent, Department

__all__ = [
    "EmailMessage",
    "PushSubscription",
    "EMAIL_STATUSES",
    "Invoice",
    "InvoiceItem",
    "Payment",
    "INVOICE_STATUSES",
    "PAYMENT_METHODS",
    "Quotation",
    "QuotationItem",
    "QUOTATION_STATUSES",
    "DISCOUNT_TYPES",
    "ServicePrice",
    "Service",
    "SERVICE_CURRENCIES",
    "SERVICE_CATEGORIES",
    "PRICING_TYPES",
    "ACTIVE_RUN_STATUSES",
    "RUN_STATUSES",
    "STEP_STATUSES",
    "TRIGGERS",
    "Workflow",
    "WorkflowRun",
    "WorkflowRunStep",
    "AGENT_TASK_KINDS",
    "PROJECT_TASK_KINDS",
    "AGENT_TASK_STATUSES",
    "AgentMemory",
    "AgentTask",
    "MEMORY_KINDS",
    "AI_RUN_STATUSES",
    "AIRun",
    "AGENT_STATUSES",
    "Agent",
    "AuditLog",
    "Base",
    "CLIENT_LANGUAGES",
    "CLIENT_SOURCES",
    "CLIENT_STATUSES",
    "Client",
    "ACTIVITY_KINDS",
    "LEAD_CURRENCIES",
    "LEAD_STAGES",
    "CLOSED_STAGES",
    "DoNotContact",
    "LeadFinding",
    "OPEN_STAGES",
    "Lead",
    "LeadActivity",
    "ACTIVE_PROJECT_STATUSES",
    "PROJECT_PRIORITIES",
    "PROJECT_STATUSES",
    "PROJECT_TYPES",
    "Project",
    "ProjectMilestone",
    "OPEN_TASK_STATUSES",
    "TASK_STATUSES",
    "Task",
    "TaskOutput",
    "TaskStage",
    "LeadCampaign",
    "OutboundMessage",
    "InboundEmail",
    "INBOUND_KINDS",
    "MESSAGE_KINDS",
    "MESSAGE_STATUSES",
    "STAGE_STATUSES",
    "OUTPUT_STATUSES",
    "APPROVAL_STATUSES",
    "RELATED_TYPES",
    "ApprovalRequest",
    "SystemControl",
    "Department",
    "Notification",
    "Permission",
    "Role",
    "User",
    "UserSession",
    "role_permissions",
    "user_roles",
]
