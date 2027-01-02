"""Lead generation report (Phase 13.3): where new leads come from, what happens to them, and what works.

Rules and counts only (no AI, no tokens). Leads are counted by the day they were added and followed to where they
are now ("cohort"): a lead added in the period that has replied since counts as replied. Messages are counted by the
day they were sent. The pipeline, follow-ups and campaigns are as they are today.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Agent, Lead, LeadCampaign, OutboundMessage
from app.models.leads import LEAD_STAGES, OPEN_STAGES

CONTACTED = ("contacted", "responded", "proposal", "negotiation", "won")
REPLIED = ("responded", "proposal", "negotiation", "won")
MIN_SAMPLE = 5   # industries / cities with fewer leads are listed but not ranked


def _bounds(settings: Settings, start: date, end: date) -> tuple[datetime, datetime]:
    tz = settings.company_tz
    return datetime.combine(start, time.min, tzinfo=tz), datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)


def _rate(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def _counts(rows) -> dict[str, int]:
    return {k or "unknown": int(v) for k, v in rows}


def build(db: Session, settings: Settings, start: date, end: date, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(settings.company_tz)
    t0, t1 = _bounds(settings, start, end)
    in_period = (Lead.created_at >= t0) & (Lead.created_at < t1)
    contacted = Lead.stage.in_(CONTACTED)
    replied = Lead.stage.in_(REPLIED)
    messaged = select(OutboundMessage.lead_id).where(OutboundMessage.status == "sent", OutboundMessage.lead_id.is_not(None)).scalar_subquery()
    reached = contacted | Lead.id.in_(messaged)

    def funnel(*conds) -> dict[str, int]:
        q = select(func.count(), func.count().filter(reached), func.count().filter(replied), func.count().filter(Lead.stage == "won"),
                   func.count().filter(Lead.stage.in_(("lost", "not_relevant")))).where(in_period, *conds)
        found, c, r, w, lost = db.execute(q).one()
        return {"found": found, "contacted": c, "replied": r, "won": w, "lost": lost,
                "contact_rate": _rate(c, found), "reply_rate": _rate(r, c), "win_rate": _rate(w, found)}

    totals = funnel()
    by_source = _counts(db.execute(select(Lead.source, func.count()).where(in_period).group_by(Lead.source)).all())

    def breakdown(col) -> list[dict[str, Any]]:
        rows = db.execute(select(col, func.count(), func.count().filter(reached), func.count().filter(replied), func.count().filter(Lead.stage == "won"))
                          .where(in_period).group_by(col)).all()
        out = [{"name": k or "—", "found": f, "contacted": c, "replied": r, "won": w, "reply_rate": _rate(r, c), "ranked": f >= MIN_SAMPLE}
               for k, f, c, r, w in rows]
        return sorted(out, key=lambda x: (not x["ranked"], -(x["reply_rate"] or 0), -x["found"]))[:15]

    # messages sent in the period
    m_in = (OutboundMessage.sent_at >= t0) & (OutboundMessage.sent_at < t1)
    sent = db.execute(select(OutboundMessage.kind, func.count(), func.count().filter(OutboundMessage.auto.is_(True)))
                      .where(OutboundMessage.status == "sent", m_in).group_by(OutboundMessage.kind)).all()
    by_agent = db.execute(select(Agent.key, Agent.name, Agent.name_ar, func.count()).select_from(OutboundMessage)
                          .join(Agent, Agent.id == OutboundMessage.agent_id)
                          .where(OutboundMessage.status == "sent", m_in).group_by(Agent.key, Agent.name, Agent.name_ar)).all()
    c_in = (OutboundMessage.created_at >= t0) & (OutboundMessage.created_at < t1)
    other = _counts(db.execute(select(OutboundMessage.status, func.count())
                               .where(c_in, OutboundMessage.status.in_(("rejected", "send_failed", "draft_failed", "expired", "cancelled")))
                               .group_by(OutboundMessage.status)).all())
    waiting = db.scalar(select(func.count()).select_from(OutboundMessage).where(OutboundMessage.status == "pending_approval")) or 0
    wa_ready = db.scalar(select(func.count()).select_from(OutboundMessage).where(OutboundMessage.status == "ready")) or 0   # Phase 15.1
    by_channel = {"email": 0, "whatsapp": 0} | _counts(db.execute(select(OutboundMessage.channel, func.count())
                                                                  .where(OutboundMessage.status == "sent", m_in).group_by(OutboundMessage.channel)).all())
    # leads written to in the period: how many replied since
    written = select(OutboundMessage.lead_id).where(OutboundMessage.status == "sent", m_in, OutboundMessage.kind.in_(("outreach", "follow_up"))).distinct().subquery()
    w_total, w_replied = db.execute(select(func.count(), func.count().filter(replied)).where(Lead.id.in_(select(written.c.lead_id)))).one()

    # campaigns (all of them, as they are now)
    camps = []
    for c in db.scalars(select(LeadCampaign).order_by(LeadCampaign.created_at.desc()).limit(30)):
        f, ct, r, w = db.execute(select(func.count(), func.count().filter(reached), func.count().filter(replied), func.count().filter(Lead.stage == "won"))
                                 .where(Lead.campaign_id == c.id)).one()
        camps.append({"id": str(c.id), "code": c.code, "name": c.name, "goal": c.goal, "city": c.city, "active": c.is_active,
                      "found": f, "contacted": ct, "replied": r, "won": w, "reply_rate": _rate(r, ct)})
    by_goal: dict[str, dict[str, int]] = {}
    for x in camps:
        g = by_goal.setdefault(x["goal"], {"found": 0, "contacted": 0, "replied": 0, "won": 0})
        for k in g:
            g[k] += x[k]

    # today
    open_ = Lead.stage.in_(OPEN_STAGES)
    day_end = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=settings.company_tz)
    pipeline = {k: 0 for k in LEAD_STAGES} | _counts(db.execute(select(Lead.stage, func.count()).group_by(Lead.stage)).all())
    follow = db.execute(select(func.count().filter(Lead.next_follow_up_at < now), func.count().filter((Lead.next_follow_up_at >= now) & (Lead.next_follow_up_at < day_end)))
                        .where(open_, Lead.next_follow_up_at.is_not(None))).one()
    hot_waiting = db.scalar(select(func.count()).select_from(Lead).where(Lead.stage == "new", Lead.priority == "high")) or 0
    with_email = db.scalar(select(func.count()).select_from(Lead).where(Lead.stage.in_(("new", "researching", "qualified", "contact_prepared")),
                                                                        Lead.email.is_not(None))) or 0
    pre = db.scalar(select(func.count()).select_from(Lead).where(Lead.stage.in_(("new", "researching", "qualified", "contact_prepared")))) or 0

    return {
        "period": {"from": start, "to": end},
        "totals": totals,
        "by_source": by_source,
        "by_industry": breakdown(Lead.industry),
        "by_city": breakdown(Lead.city),
        "messages": {
            "sent": sum(n for _, n, _ in sent), "automatic": sum(a for _, _, a in sent),
            "by_kind": {k: n for k, n, _ in sent},
            "by_employee": [{"key": k, "name": n, "name_ar": na, "sent": c} for k, n, na, c in sorted(by_agent, key=lambda r: -r[3])],
            "not_sent": other, "waiting_approval": waiting, "by_channel": by_channel, "whatsapp_to_send": wa_ready,
            "leads_written": w_total, "leads_replied": w_replied, "reply_rate": _rate(w_replied, w_total),
        },
        "campaigns": camps, "by_goal": by_goal,
        "now": {"pipeline": pipeline, "follow_ups_overdue": follow[0], "follow_ups_today": follow[1], "high_priority_new": hot_waiting,
                "not_contacted": pre, "not_contacted_with_email": with_email},
    }


def summary_lines(r: dict[str, Any], lang: str) -> list[str]:
    """A few lines for the weekly notification."""
    t, m, n = r["totals"], r["messages"], r["now"]
    if lang == "ar":
        out = [f"عملاء جداد: {t['found']} · اتواصلنا مع {t['contacted']} · ردّوا {t['replied']} · اتقفل {t['won']}",
               f"رسايل اتبعتت: {m['sent']} (منها {m['automatic']} تلقائي، {m['by_channel']['whatsapp']} واتساب) · مستنية موافقتك: {m['waiting_approval']}"
               + (f" · واتساب مستني تبعته: {m['whatsapp_to_send']}" if m["whatsapp_to_send"] else "")]
        if m["leads_written"]:
            out.append(f"من اللي كتبنالهم: {m['leads_replied']} من {m['leads_written']} ردّوا")
        if n["follow_ups_overdue"]:
            out.append(f"متابعات متأخرة: {n['follow_ups_overdue']}")
        if n["high_priority_new"]:
            out.append(f"عملاء أولوية عالية لسه محدش كلمهم: {n['high_priority_new']}")
        best = next((x for x in r["by_industry"] if x["ranked"] and x["reply_rate"]), None)
        if best:
            out.append(f"أحسن مجال في الردود: {best['name']} ({best['reply_rate']}%)")
        return out
    out = [f"New leads: {t['found']} · contacted {t['contacted']} · replied {t['replied']} · won {t['won']}",
           f"Messages sent: {m['sent']} ({m['automatic']} automatic, {m['by_channel']['whatsapp']} on WhatsApp) · waiting for your approval: {m['waiting_approval']}"
           + (f" · WhatsApp waiting for you to send: {m['whatsapp_to_send']}" if m["whatsapp_to_send"] else "")]
    if m["leads_written"]:
        out.append(f"Of the leads written to: {m['leads_replied']} of {m['leads_written']} replied")
    if n["follow_ups_overdue"]:
        out.append(f"Overdue follow-ups: {n['follow_ups_overdue']}")
    if n["high_priority_new"]:
        out.append(f"High-priority leads nobody contacted yet: {n['high_priority_new']}")
    best = next((x for x in r["by_industry"] if x["ranked"] and x["reply_rate"]), None)
    if best:
        out.append(f"Best industry for replies: {best['name']} ({best['reply_rate']}%)")
    return out

