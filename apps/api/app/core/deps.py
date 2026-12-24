"""Request dependencies: database session, current user, permission checks."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.database import get_engine, get_sessionmaker
from app.core.security import token_hash
from app.models import Permission, Role, User, UserSession, role_permissions, user_roles


def get_db(request: Request) -> Iterator[Session]:
    settings = request.app.state.settings
    engine = get_engine(settings.database_url, settings.db_connect_timeout)
    db = get_sessionmaker(engine)()
    try:
        yield db
    finally:
        db.close()


@dataclass
class AuthContext:
    user: User
    session: UserSession
    roles: list[str]
    permissions: set[str]

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def not_authenticated(code: str = "not_authenticated") -> HTTPException:
    return HTTPException(status_code=401, detail={"code": code, "message": "Sign in required"})


def load_roles_and_permissions(db: Session, user: User) -> tuple[list[str], set[str]]:
    roles = list(
        db.scalars(select(Role.key).join(user_roles, user_roles.c.role_id == Role.id).where(user_roles.c.user_id == user.id))
    )
    perms = set(
        db.scalars(
            select(Permission.key)
            .join(role_permissions, role_permissions.c.permission_id == Permission.id)
            .join(user_roles, user_roles.c.role_id == role_permissions.c.role_id)
            .where(user_roles.c.user_id == user.id)
        )
    )
    return sorted(roles), perms


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    """The signed-in user, or 401. Valid = known token, not revoked, not expired, user active."""
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise not_authenticated()
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    now = utcnow()
    if session is None or session.revoked_at is not None:
        raise not_authenticated("session_invalid")
    if session.expires_at <= now:
        raise not_authenticated("session_expired")
    user = session.user
    if not user.is_active:
        raise not_authenticated("account_inactive")
    # Record activity at most once a minute to avoid a write on every request.
    if session.last_seen_at is None or now - session.last_seen_at > timedelta(minutes=1):
        session.last_seen_at = now
        db.commit()
    roles, perms = load_roles_and_permissions(db, user)
    return AuthContext(user=user, session=session, roles=roles, permissions=perms)


def require_permission(permission: str) -> Callable[..., AuthContext]:
    """Dependency factory: 403 (and an audit entry) when the user lacks `permission`."""

    def checker(request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> AuthContext:
        if not auth.can(permission):
            audit.record(
                db,
                "auth.permission_denied",
                request=request,
                user=auth.user,
                details={"permission": permission, "path": request.url.path, "method": request.method},
            )
            db.commit()
            raise HTTPException(
                status_code=403,
                detail={"code": "permission_denied", "message": "You do not have permission", "permission": permission},
            )
        return auth

    return checker
