"""Clients: list (search, filters, paging), detail, create, update, delete.

Read: clients.read · Change: clients.manage. Every change is audited with old -> new values.
Leads and the sales pipeline are a separate module (5.4); projects and invoices will link to
clients in later modules.
"""

import re
import uuid
from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.core.phone import InvalidPhone, normalize_phone, phone_digits_for_search
from app.models import Client, User

router = APIRouter(prefix="/clients", tags=["clients"])

READ = require_permission("clients.read")
MANAGE = require_permission("clients.manage")

Status = Literal["active", "on_hold", "former"]
Source = Literal["referral", "website", "social_media", "freelance_platform", "outreach", "event", "public_data", "other"]   # public_data: Phase 13.1
Language = Literal["ar", "en"]

HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
NOTES_PREVIEW = 200


def problem(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = field
    return HTTPException(status_code=status, detail=detail)


# ---------- schemas ----------

class UserRef(BaseModel):
    id: str
    full_name: str
    email: str


class ClientItem(BaseModel):
    id: str
    name: str
    contact_name: str | None
    email: str | None
    phone: str | None
    country: str | None
    city: str | None
    source: str
    status: str
    owner: UserRef | None
    created_at: datetime
    updated_at: datetime


class ClientDetail(ClientItem):
    website: str | None
    industry: str | None
    preferred_language: str
    notes: str | None
    created_by: UserRef | None


class ClientPage(BaseModel):
    items: list[ClientItem]
    total: int
    limit: int
    offset: int


def _blank_to_none(v: Any) -> Any:
    if isinstance(v, str):
        v = " ".join(v.split()) if "\n" not in v else v.strip()
        return v or None
    return v


class _ClientFields(BaseModel):
    contact_name: str | None = Field(None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=30)
    phone_country: str | None = Field(None, pattern=r"^[A-Za-z]{2}$", description="Country of a phone written without +, e.g. EG")
    website: str | None = Field(None, max_length=255)
    country: str | None = Field(None, max_length=80)
    city: str | None = Field(None, max_length=80)
    industry: str | None = Field(None, max_length=100)
    notes: str | None = Field(None, max_length=5000)
    owner_user_id: uuid.UUID | None = None

    _blank = field_validator(
        "contact_name", "email", "phone", "website", "country", "city", "industry", "notes", mode="before"
    )(lambda cls, v: _blank_to_none(v))


class ClientCreate(_ClientFields):
    name: str = Field(min_length=1, max_length=200)
    source: Source = "other"
    status: Status = "active"
    preferred_language: Language = "ar"

    _name = field_validator("name", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


class ClientUpdate(_ClientFields):
    name: str | None = Field(None, min_length=1, max_length=200)
    source: Source | None = None
    status: Status | None = None
    preferred_language: Language | None = None

    _name = field_validator("name", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


# ---------- helpers ----------

def user_ref(u: User | None) -> UserRef | None:
    return UserRef(id=str(u.id), full_name=u.full_name, email=u.email) if u else None


def item(c: Client, users: dict[uuid.UUID, User]) -> dict[str, Any]:
    return dict(
        id=str(c.id), name=c.name, contact_name=c.contact_name, email=c.email, phone=c.phone, country=c.country, city=c.city,
        source=c.source, status=c.status, owner=user_ref(users.get(c.owner_user_id)) if c.owner_user_id else None,
        created_at=c.created_at, updated_at=c.updated_at,
    )


def detail(db: Session, c: Client) -> dict[str, Any]:
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_([x for x in (c.owner_user_id, c.created_by_user_id) if x])))}
    return {
        **item(c, users),
        "website": c.website, "industry": c.industry, "preferred_language": c.preferred_language, "notes": c.notes,
        "created_by": user_ref(users.get(c.created_by_user_id)) if c.created_by_user_id else None,
    }


def snapshot(c: Client) -> dict[str, Any]:
    notes = c.notes or None
    if notes and len(notes) > NOTES_PREVIEW:
        notes = notes[:NOTES_PREVIEW] + "…"
    return {
        "name": c.name, "contact_name": c.contact_name, "email": c.email, "phone": c.phone, "website": c.website,
        "country": c.country, "city": c.city, "industry": c.industry, "source": c.source, "status": c.status,
        "preferred_language": c.preferred_language, "notes": notes,
        "owner_user_id": str(c.owner_user_id) if c.owner_user_id else None,
    }


def get_or_404(db: Session, client_id: str) -> Client:
    try:
        cid = uuid.UUID(client_id)
    except ValueError:
        raise problem(404, "client_not_found", "Client not found") from None
    c = db.get(Client, cid)
    if c is None:
        raise problem(404, "client_not_found", "Client not found")
    return c


def clean_phone(v: str | None, country: str | None = None) -> str | None:
    if v is None:
        return None
    try:
        return normalize_phone(v, country)
    except InvalidPhone as e:
        raise problem(422, "invalid_phone", str(e), "phone") from None


def clean_website(v: str | None) -> str | None:
    if v is None:
        return None
    url = v if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", v) else f"https://{v}"
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in ("http", "https") or " " in url or not HOST_RE.match(host) or parts.username or parts.password:
        raise problem(422, "invalid_website", "Enter a website like example.com or https://example.com", "website")
    return url


def check_owner(db: Session, owner_id: uuid.UUID | None) -> None:
    if owner_id is None:
        return
    u = db.get(User, owner_id)
    if u is None or not u.is_active:
        raise problem(422, "invalid_owner", "The account manager must be an active user", "owner_user_id")


def check_unique(db: Session, name: str | None, email: str | None, exclude: uuid.UUID | None = None) -> None:
    def taken(cond) -> bool:
        stmt = select(Client.id).where(cond)
        if exclude:
            stmt = stmt.where(Client.id != exclude)
        return db.scalar(stmt.limit(1)) is not None

    if name and taken(func.lower(Client.name) == name.lower()):
        raise problem(409, "name_taken", "A client with this name already exists", "name")
    if email and taken(func.lower(Client.email) == email.lower()):
        raise problem(409, "email_taken", "A client with this email already exists", "email")


def commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "conflict", "Another client with the same name or email was just saved") from None


# ---------- endpoints ----------

@router.get("", response_model=ClientPage, summary="List clients")
def list_clients(
    q: str | None = Query(None, max_length=100),
    status: Status | None = None,
    source: Source | None = None,
    owner: str | None = Query(None, description="A user id, or 'none' for clients without an account manager"),
    sort: Literal["name", "recent"] = "name",
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    conds = []
    if status:
        conds.append(Client.status == status)
    if source:
        conds.append(Client.source == source)
    if owner == "none":
        conds.append(Client.owner_user_id.is_(None))
    elif owner:
        try:
            conds.append(Client.owner_user_id == uuid.UUID(owner))
        except ValueError:
            raise problem(422, "invalid_owner", "Unknown account manager", "owner") from None
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        digits = phone_digits_for_search(q)
        conds.append(
            or_(
                func.lower(Client.name).like(like), func.lower(Client.contact_name).like(like),
                func.lower(Client.email).like(like), func.lower(Client.city).like(like),
                func.lower(Client.country).like(like),
                *([Client.phone.like(f"%{digits}%")] if digits else []),
            )
        )
    total = db.scalar(select(func.count()).select_from(Client).where(*conds)) or 0
    order = (Client.created_at.desc(), Client.id) if sort == "recent" else (func.lower(Client.name), Client.id)
    rows = list(db.scalars(select(Client).where(*conds).order_by(*order).limit(limit).offset(offset)))
    owner_ids = {c.owner_user_id for c in rows if c.owner_user_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(owner_ids)))} if owner_ids else {}
    return {"items": [item(c, users) for c in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{client_id}", response_model=ClientDetail, summary="Client details")
def get_client(client_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(db, get_or_404(db, client_id))


@router.post("", response_model=ClientDetail, status_code=201, summary="Add a client")
def create_client(body: ClientCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    if not body.name:
        raise problem(422, "required", "name cannot be empty", "name")
    phone = clean_phone(body.phone, body.phone_country)
    website = clean_website(body.website)
    email = body.email.lower() if body.email else None
    check_owner(db, body.owner_user_id)
    check_unique(db, body.name, email)
    c = Client(
        name=body.name, contact_name=body.contact_name, email=email, phone=phone, website=website, country=body.country,
        city=body.city, industry=body.industry, source=body.source, status=body.status, preferred_language=body.preferred_language,
        notes=body.notes, owner_user_id=body.owner_user_id, created_by_user_id=auth.user.id,
    )
    db.add(c)
    db.flush()
    db.refresh(c)
    audit.record(db, "client.created", request=request, user=auth.user, entity_type="client", entity_id=c.id, details=snapshot(c))
    commit_or_conflict(db)
    db.refresh(c)
    return detail(db, c)


@router.patch("/{client_id}", response_model=ClientDetail, summary="Update a client")
def update_client(client_id: str, body: ClientUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    c = get_or_404(db, client_id)
    sent = body.model_fields_set
    for f in ("name", "source", "status", "preferred_language"):
        if f in sent and getattr(body, f) is None:
            raise problem(422, "required", f"{f} cannot be empty", f)
    before = snapshot(c)
    values: dict[str, Any] = {f: getattr(body, f) for f in sent if f != "phone_country"}
    if "phone" in sent:
        values["phone"] = clean_phone(body.phone, body.phone_country)
    if "website" in sent:
        values["website"] = clean_website(body.website)
    if "email" in sent:
        values["email"] = body.email.lower() if body.email else None
    if "owner_user_id" in sent and body.owner_user_id != c.owner_user_id:
        check_owner(db, body.owner_user_id)
    check_unique(
        db,
        values["name"] if "name" in sent and values["name"].lower() != c.name.lower() else None,
        values["email"] if "email" in sent and values["email"] and values["email"] != (c.email or "") else None,
        exclude=c.id,
    )
    for f, v in values.items():
        setattr(c, f, v)
    db.flush()
    db.refresh(c)
    after = snapshot(c)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        action = "client.status_changed" if list(changes) == ["status"] else "client.updated"
        audit.record(db, action, request=request, user=auth.user, entity_type="client", entity_id=c.id, details={"name": c.name, "changes": changes})
    commit_or_conflict(db)
    db.refresh(c)
    return detail(db, c)


@router.delete("/{client_id}", status_code=204, summary="Delete a client")
def delete_client(client_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    c = get_or_404(db, client_id)
    from app.models import Project  # local import: projects build on clients

    n = db.scalar(select(func.count()).select_from(Project).where(Project.client_id == c.id)) or 0
    if n:
        exc = problem(409, "client_has_projects", "This client has projects. Set its status to “former” instead of deleting it.")
        exc.detail["projects"] = n
        raise exc
    audit.record(db, "client.deleted", request=request, user=auth.user, entity_type="client", entity_id=c.id, details=snapshot(c))
    db.flush()
    db.delete(c)
    db.commit()
    return Response(status_code=204)
