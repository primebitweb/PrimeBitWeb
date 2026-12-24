"""Users: read-only list (for choosing a department manager). Requires users.read.

Creating and editing users from the interface comes with HR & Administration.
"""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import AuthContext, get_db, require_permission
from app.models import User

router = APIRouter(prefix="/users", tags=["users"])


class UserItem(BaseModel):
    id: str
    full_name: str
    email: str
    is_active: bool
    roles: list[str]


@router.get("", response_model=list[UserItem], summary="List users")
def list_users(
    active_only: bool = Query(False),
    _: AuthContext = Depends(require_permission("users.read")),
    db: Session = Depends(get_db),
) -> list[UserItem]:
    stmt = select(User).order_by(User.full_name)
    if active_only:
        stmt = stmt.where(User.is_active.is_(True))
    return [
        UserItem(id=str(u.id), full_name=u.full_name, email=u.email, is_active=u.is_active, roles=sorted(r.key for r in u.roles))
        for u in db.scalars(stmt)
    ]
