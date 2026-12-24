"""Sign in, sign out, current user."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_auth, get_db, load_roles_and_permissions, utcnow
from app.core.security import hash_password, needs_rehash, new_session_token, token_hash, verify_password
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


def me_payload(user: User, roles: list[str], perms: set[str], session: UserSession) -> MeResponse:
    return MeResponse(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        roles=roles,
        permissions=sorted(perms),
        session_expires_at=session.expires_at,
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
