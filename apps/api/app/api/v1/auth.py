"""Sign in, sign out, current user."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_auth, get_db, load_roles_and_permissions, utcnow
from app.core.security import hash_password, needs_rehash, new_session_token, password_problems, token_hash, verify_password
from app.models import User, UserSession

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID = {"code": "invalid_credentials", "message": "Invalid email or password"}


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MeResponse(BaseModel):
    id: str
    email: str
    full_name: str
    preferred_language: str
    roles: list[str]
    permissions: list[str]
    session_expires_at: datetime
    last_login_at: datetime | None = None
    email_categories: list[str] = []          # Phase 11.2: notifications also emailed
    notification_email: str | None = None     # empty = the sign-in email
    push_categories: list[str] = []           # Phase 11b: notifications also pushed to your devices


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=120)
    preferred_language: Literal["ar", "en"] | None = None
    email_categories: list[Literal["approvals", "tasks", "leads", "workflows", "system"]] | None = Field(None, max_length=5)
    notification_email: EmailStr | Literal[""] | None = None
    push_categories: list[Literal["approvals", "tasks", "leads", "workflows", "system"]] | None = Field(None, max_length=5)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


def me_payload(user: User, roles: list[str], perms: set[str], session: UserSession) -> MeResponse:
    return MeResponse(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        roles=roles,
        permissions=sorted(perms),
        session_expires_at=session.expires_at,
        last_login_at=user.last_login_at,
        email_categories=list(user.email_categories or []),
        notification_email=user.notification_email,
        push_categories=list(user.push_categories or []),
    )


@router.post("/login", response_model=MeResponse, summary="Sign in with email and password")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> MeResponse:
    settings = request.app.state.settings
    email = body.email.strip().lower()
    now = utcnow()
    user = db.scalar(select(User).where(User.email == email))

    def fail(reason: str, status: int = 401, detail: dict = INVALID) -> HTTPException:
        audit.record(
            db,
            "auth.login_failed",
            request=request,
            user=user,
            actor_type="user" if user else "system",
            actor_label=email,
            details={"reason": reason},
        )
        db.commit()
        return HTTPException(status_code=status, detail=detail)

    if user is not None and user.locked_until is not None and user.locked_until > now:
        minutes = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        raise fail(
            "account_locked",
            429,
            {"code": "account_locked", "message": f"Too many failed attempts. Try again in {minutes} minute(s).", "retry_after_minutes": minutes},
        )

    password_ok = verify_password(body.password, user.password_hash if user else None)

    if user is None:
        raise fail("unknown_email")
    if not password_ok:
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.login_max_attempts:
            user.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
            user.failed_login_attempts = 0
            audit.record(
                db, "auth.account_locked", request=request, user=user,
                details={"minutes": settings.login_lock_minutes, "after_attempts": settings.login_max_attempts},
            )
        raise fail("wrong_password")
    if not user.is_active:
        raise fail("account_inactive")

    # Success
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    token = new_session_token()
    session = UserSession(
        user_id=user.id,
        token_hash=token_hash(token),
        created_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
        last_seen_at=now,
        ip_address=audit.client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:300] or None,
    )
    db.add(session)
    audit.record(db, "auth.login", request=request, user=user, entity_type="session")
    db.commit()

    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    roles, perms = load_roles_and_permissions(db, user)
    return me_payload(user, roles, perms, session)


@router.post("/logout", status_code=204, summary="Sign out (revokes this session)")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> Response:
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
        if session is not None and session.revoked_at is None:
            session.revoked_at = func.now()
            audit.record(db, "auth.logout", request=request, user=session.user, entity_type="session")
            db.commit()
    response.status_code = 204
    response.delete_cookie(settings.session_cookie_name, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure)
    return response


@router.get("/me", response_model=MeResponse, summary="The signed-in user, roles and permissions")
def me(auth: AuthContext = Depends(get_auth)) -> MeResponse:
    return me_payload(auth.user, auth.roles, auth.permissions, auth.session)


@router.patch("/me", response_model=MeResponse, summary="Update your name, language, or which notifications are also emailed")
def update_me(
    body: ProfileUpdate, request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> MeResponse:
    user = auth.user
    changes: dict[str, list[str]] = {}
    if body.full_name is not None and body.full_name.strip() and body.full_name.strip() != user.full_name:
        changes["full_name"] = [user.full_name, body.full_name.strip()]
        user.full_name = body.full_name.strip()
    if body.preferred_language is not None and body.preferred_language != user.preferred_language:
        changes["preferred_language"] = [user.preferred_language, body.preferred_language]
        user.preferred_language = body.preferred_language
    if body.email_categories is not None:
        cats = sorted(set(body.email_categories))
        if cats != sorted(user.email_categories or []):
            changes["email_categories"] = [sorted(user.email_categories or []), cats]
            user.email_categories = cats
    if body.push_categories is not None:
        cats = sorted(set(body.push_categories))
        if cats != sorted(user.push_categories or []):
            changes["push_categories"] = [sorted(user.push_categories or []), cats]
            user.push_categories = cats
    if "notification_email" in body.model_fields_set:
        new = str(body.notification_email).lower() if body.notification_email else None
        if new != user.notification_email:
            changes["notification_email"] = [user.notification_email, new]
            user.notification_email = new
    if changes:
        audit.record(db, "user.profile_updated", request=request, user=user, entity_type="user", entity_id=user.id, details={"changes": changes})
        db.commit()
    return me_payload(user, auth.roles, auth.permissions, auth.session)


@router.post("/change-password", status_code=204, summary="Change your password (signs out your other sessions)")
def change_password(
    body: PasswordChange, request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    user = auth.user
    if not verify_password(body.current_password, user.password_hash):
        audit.record(db, "user.password_change_failed", request=request, user=user, details={"reason": "wrong_current_password"})
        db.commit()
        raise HTTPException(status_code=400, detail={"code": "wrong_current_password", "message": "Current password is incorrect"})
    problems = password_problems(body.new_password, user.email, user.full_name)
    if body.new_password == body.current_password:
        problems.append("must be different from the current password")
    if problems:
        raise HTTPException(
            status_code=422,
            detail={"code": "weak_password", "message": "New password " + "; ".join(problems) + ".", "problems": problems},
        )
    user.password_hash = hash_password(body.new_password)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.id != auth.session.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
    audit.record(db, "user.password_changed", request=request, user=user, entity_type="user", entity_id=user.id, details={"other_sessions_revoked": True})
    db.commit()
    return Response(status_code=204)
