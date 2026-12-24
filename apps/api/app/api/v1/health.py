"""Health endpoint: is the API up, and can it reach PostgreSQL?"""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.core.database import check_database

router = APIRouter(tags=["health"])


class DatabaseHealth(BaseModel):
    status: Literal["ok", "unavailable"]
    error: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    database: DatabaseHealth
    time: datetime


@router.get("/health", response_model=HealthResponse, summary="API and database health")
async def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    ok, error = await run_in_threadpool(check_database, settings.database_url, settings.db_connect_timeout)
    return HealthResponse(
        status="ok" if ok else "degraded",
        service="api",
        version=settings.app_version,
        environment=settings.app_env,
        database=DatabaseHealth(status="ok" if ok else "unavailable", error=error),
        time=datetime.now(timezone.utc),
    )
