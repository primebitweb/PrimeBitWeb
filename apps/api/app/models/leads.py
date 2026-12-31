"""CRM leads (Phase 5.4): people or companies who may become clients, and what was done with them.

A lead moves through stages new → researching → qualified → contact prepared → contacted → responded →
proposal → negotiation → won / lost / not relevant (Phase 11b added researching, contact prepared, responded,
negotiation and not relevant). A won lead can be converted into a client (one click) and keeps a link to it.
Activities are the human record of calls, messages, meetings and notes — nothing here contacts anyone
automatically.

Phase 11b (Lead Generation Center, foundation): priority, a score that keeps its reasons, where and when the
lead was found, findings that each say whether they are verified / an AI assessment / an estimate / missing and
where they came from, a domain key against duplicates, and the do-not-contact list.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, Sequence, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.phone import E164_PATTERN
from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.clients import CLIENT_SOURCES, Client, _in
from app.models.identity import User

LEAD_STAGES = ("new", "researching", "qualified", "contact_prepared", "contacted", "responded", "proposal", "negotiation",
               "won", "lost", "not_relevant")
OPEN_STAGES = ("new", "researching", "qualified", "contact_prepared", "contacted", "responded", "proposal", "negotiation")
CLOSED_STAGES = ("won", "lost", "not_relevant")
PRIORITIES = ("low", "normal", "high")
FINDING_AREAS = ("design", "wordpress", "speed", "mobile", "technical", "ecommerce", "conversion", "maintenance",
                 "business", "contact", "other")
FINDING_BASES = ("verified", "ai_assessment", "estimate", "missing")
DNC_KINDS = ("email", "phone", "domain")
LEAD_CURRENCIES = ("EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP")
ACTIVITY_KINDS = ("note", "call", "whatsapp", "email", "meeting")


class Lead(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "leads"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("stage", LEAD_STAGES), name="stage_valid"),
        CheckConstraint(_in("source", CLIENT_SOURCES), name="source_valid"),
        CheckConstraint(_in("currency", LEAD_CURRENCIES), name="currency_valid"),
        CheckConstraint("estimated_value IS NULL OR estimated_value >= 0", name="value_not_negative"),
        CheckConstraint(f"phone ~ '{E164_PATTERN}'", name="phone_e164"),
        CheckConstraint("stage <> 'lost' OR length(trim(coalesce(lost_reason, ''))) > 0", name="lost_needs_reason"),
        CheckConstraint("converted_client_id IS NULL OR converted_at IS NOT NULL", name="converted_has_date"),
        CheckConstraint(_in("priority", PRIORITIES), name="priority_valid"),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        CheckConstraint("score IS NULL OR scored_at IS NOT NULL", name="score_has_date"),
        Index("uq_leads_external_ref", "external_ref", unique=True, postgresql_where=text("external_ref IS NOT NULL")),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)  # company or person
    contact_name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(16))
    website: Mapped[str | None] = mapped_column(String(255))
    country: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(80))
    service: Mapped[str | None] = mapped_column(String(200))  # what they want, e.g. "WooCommerce store"
    source: Mapped[str] = mapped_column(String(30), nullable=False, server_default="other")
    stage: Mapped[str] = mapped_column(String(20), nullable=False, server_default="new", index=True)
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="EGP")
    lost_reason: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    next_follow_up_note: Mapped[str | None] = mapped_column(String(300))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    # Set together when a won lead becomes (or is linked to) a client. Deleting the client keeps the lead.
    converted_client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 11b
    industry: Mapped[str | None] = mapped_column(String(120), index=True)
    domain: Mapped[str | None] = mapped_column(String(255), index=True)   # from website, e.g. "shop.example.com": finds duplicates
    priority: Mapped[str] = mapped_column(String(10), nullable=False, server_default="normal", index=True)
    score: Mapped[int | None] = mapped_column(Integer, index=True)            # 0-100, the sum of its reasons
    score_reasons: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scored_by: Mapped[str | None] = mapped_column(String(200))               # who set it: a person or an AI employee
    found_url: Mapped[str | None] = mapped_column(String(500))              # where the lead was found
    found_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    next_action: Mapped[str | None] = mapped_column(String(300))            # recommended next step
    # Phase 11b.2: the last website analysis (measured facts and the suggested score; see app/core/lead_analysis.py)
    analysis: Mapped[dict | None] = mapped_column(JSONB)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 13.1: found by a lead campaign in public data; external_ref is the source's id (e.g. "overture:<GERS id>")
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("lead_campaigns.id", ondelete="SET NULL"), index=True)
    external_ref: Mapped[str | None] = mapped_column(String(120))

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_user_id])
    converted_client: Mapped[Client | None] = relationship(foreign_keys=[converted_client_id])
    activities: Mapped[list["LeadActivity"]] = relationship(back_populates="lead", cascade="all, delete-orphan", passive_deletes=True)


class LeadActivity(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "lead_activities"
    __table_args__ = (
        CheckConstraint(_in("kind", ACTIVITY_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(body)) > 0", name="body_not_blank"),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    lead: Mapped[Lead] = relationship(back_populates="activities")


class LeadFinding(UUIDPrimaryKey, Timestamps, Base):
    """One fact or opinion about a lead, with what it rests on (Phase 11b). Never written without a basis."""

    __tablename__ = "lead_findings"
    __table_args__ = (
        CheckConstraint(_in("area", FINDING_AREAS), name="area_valid"),
        CheckConstraint(_in("basis", FINDING_BASES), name="basis_valid"),
        CheckConstraint("length(trim(statement)) > 0", name="statement_not_blank"),
        CheckConstraint("basis <> 'verified' OR source_url IS NOT NULL", name="verified_has_source"),
        # Findings made by a check (website analysis, a saved AI report) carry its key, so running it again replaces them.
        Index("uq_lead_findings_lead_check", "lead_id", "check_key", unique=True, postgresql_where=text("check_key IS NOT NULL")),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    area: Mapped[str] = mapped_column(String(20), nullable=False)
    basis: Mapped[str] = mapped_column(String(20), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    check_key: Mapped[str | None] = mapped_column(String(80))   # e.g. "site.https", "omar.LRS-0007.1"


class DoNotContact(UUIDPrimaryKey, Timestamps, Base):
    """Emails, phones and website domains that must not be contacted or rediscovered (Phase 11b)."""

    __tablename__ = "do_not_contact"
    __table_args__ = (
        CheckConstraint(_in("kind", DNC_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(value)) > 0", name="value_not_blank"),
        UniqueConstraint("kind", "value", name="uq_do_not_contact_kind_value"),
    )

    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[str] = mapped_column(String(255), nullable=False)   # lower-case email, E.164 phone, or domain
    reason: Mapped[str | None] = mapped_column(String(300))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


campaign_number_seq = Sequence("lead_campaign_number_seq", start=1)
CAMPAIGN_JOBS = ("idle", "scanning", "previewing", "importing", "failed")
CAMPAIGN_GOALS = ("no_website", "improve_website", "partners")   # new website / better website / companies to work with
CAMPAIGN_COUNTRIES = ("EG", "SA")


class LeadCampaign(UUIDPrimaryKey, Timestamps, Base):
    """A search for new leads in public data (Phase 13.1): one city, some industries, filters and limits.
    Scanning and previewing change nothing; importing adds new leads (no duplicates, never do-not-contact ones)."""

    __tablename__ = "lead_campaigns"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("country", CAMPAIGN_COUNTRIES), name="country_valid"),
        CheckConstraint(_in("job", CAMPAIGN_JOBS), name="job_valid"),
        CheckConstraint(_in("goal", CAMPAIGN_GOALS), name="goal_valid"),
        CheckConstraint("per_run_limit BETWEEN 1 AND 200", name="per_run_limit_range"),
        CheckConstraint("total_limit BETWEEN 1 AND 2000", name="total_limit_range"),
        CheckConstraint("min_confidence >= 0 AND min_confidence <= 1", name="confidence_range"),
        CheckConstraint("min_lon < max_lon AND min_lat < max_lat", name="area_valid"),
        CheckConstraint("job <> 'failed' OR job_error IS NOT NULL", name="failure_has_error"),
    )

    number: Mapped[int] = mapped_column(Integer, campaign_number_seq, server_default=campaign_number_seq.next_value(), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    city: Mapped[str] = mapped_column(String(60), nullable=False)          # a preset key (e.g. "mansoura") or "custom"
    min_lon: Mapped[Decimal] = mapped_column(Numeric(9, 5), nullable=False)
    min_lat: Mapped[Decimal] = mapped_column(Numeric(9, 5), nullable=False)
    max_lon: Mapped[Decimal] = mapped_column(Numeric(9, 5), nullable=False)
    max_lat: Mapped[Decimal] = mapped_column(Numeric(9, 5), nullable=False)
    industries: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    goal: Mapped[str] = mapped_column(String(20), nullable=False, server_default="no_website")
    analyze_websites: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))   # improve_website: read each new lead's site
    require_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))   # phone, email or social
    min_confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, server_default=text("0.6"))
    per_run_limit: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("50"))
    total_limit: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("300"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    imported_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # the background job (one at a time) and what it found
    job: Mapped[str] = mapped_column(String(20), nullable=False, server_default="idle")
    job_error: Mapped[str | None] = mapped_column(String(500))
    job_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release: Mapped[str | None] = mapped_column(String(40))                 # the Overture release used
    scan: Mapped[dict | None] = mapped_column(JSONB)                        # counts per industry
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    preview: Mapped[dict | None] = mapped_column(JSONB)                     # the places an import would add now
    previewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_import: Mapped[dict | None] = mapped_column(JSONB)                 # what the last import added or skipped
    last_import_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    @property
    def code(self) -> str:
        return f"LCP-{self.number:04d}"
