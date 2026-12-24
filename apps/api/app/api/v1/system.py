"""System overview: schema version and row counts. Requires a signed-in user."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.core.database import get_engine
from app.core.deps import AuthContext, get_auth
from app.db.init import current_revision, head_revision, row_counts

router = APIRouter(prefix="/system", tags=["system"])


class SystemOverview(BaseModel):
    schema_revision: str | None
    schema_head: str | None
    schema_up_to_date: bool
    counts: dict[str, int]


@router.get("/overview", response_model=SystemOverview, summary="Database schema version and row counts")
def overview(request: Request, _: AuthContext = Depends(get_auth)) -> SystemOverview:
    settings = request.app.state.settings
    try:
        engine = get_engine(settings.database_url, settings.db_connect_timeout)
        revision = current_revision(engine)
        counts = row_counts(engine) if revision else {}
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable", "error": type(exc).__name__},
        ) from None
    head = head_revision()
    return SystemOverview(
        schema_revision=revision,
        schema_head=head,
        schema_up_to_date=revision is not None and revision == head,
        counts=counts,
    )
