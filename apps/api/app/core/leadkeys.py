"""Duplicate keys and the do-not-contact list for leads (Phase 11b).

A lead is the same company when it shares a website domain, an email or a phone (E.164) with another lead.
Keys are normalised here so every entry point (screens, website form, research later) compares the same way.
"""

from __future__ import annotations

import re
import uuid
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import DoNotContact, Lead

# Shared hosts: a lead "on" one of these is identified by its own page, not by the domain.
SHARED_HOSTS = {"facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "tiktok.com", "youtube.com",
                "wa.me", "whatsapp.com", "linktr.ee", "google.com", "maps.google.com", "goo.gl", "bit.ly", "t.me",
                "salla.sa", "zid.store", "myshopify.com", "wixsite.com", "wordpress.com", "blogspot.com", "github.io"}


def domain_of(website: str | None) -> str | None:
    """'https://www.Shop.example.com/ar' -> 'shop.example.com'. A page on a shared host keeps its first path part
    (facebook.com/brand, brand.myshopify.com stays as is because the sub-domain is the shop)."""
    if not website:
        return None
    url = website if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", website) else f"https://{website}"
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.").rstrip(".")
    if not host:
        return None
    if host in SHARED_HOSTS:
        first = parts.path.strip("/").split("/")[0].lower()
        return f"{host}/{first}"[:255] if first else None
    return host[:255]


def email_key(email: str | None) -> str | None:
    return email.strip().lower() if email and email.strip() else None


def duplicates(db: Session, *, email: str | None, phone: str | None, domain: str | None,
               exclude: uuid.UUID | None = None, limit: int = 5) -> list[tuple[Lead, list[str]]]:
    """Other leads sharing a key, with which keys matched."""
    conds = []
    if email:
        conds.append(func.lower(Lead.email) == email)
    if phone:
        conds.append(Lead.phone == phone)
    if domain:
        conds.append(Lead.domain == domain)
    if not conds:
        return []
    q = select(Lead).where(or_(*conds))
    if exclude:
        q = q.where(Lead.id != exclude)
    out = []
    for lead in db.scalars(q.order_by(Lead.created_at).limit(limit)):
        matched = [k for k, ok in (("email", email and (lead.email or "").lower() == email), ("phone", phone and lead.phone == phone),
                                   ("domain", domain and lead.domain == domain)) if ok]
        out.append((lead, matched))
    return out


def dnc_values(email: str | None, phone: str | None, domain: str | None) -> list[tuple[str, str]]:
    return [(k, v) for k, v in (("email", email), ("phone", phone), ("domain", domain)) if v]


def dnc_matches(db: Session, *, email: str | None, phone: str | None, domain: str | None) -> list[DoNotContact]:
    pairs = dnc_values(email, phone, domain)
    if not pairs:
        return []
    return list(db.scalars(select(DoNotContact).where(or_(*[(DoNotContact.kind == k) & (DoNotContact.value == v) for k, v in pairs]))
                           .order_by(DoNotContact.created_at)))
