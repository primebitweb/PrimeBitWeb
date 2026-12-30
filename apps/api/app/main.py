"""PrimeBitWeb AI Company OS - FastAPI application."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, OperationalError

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.database import dispose_engines
from app.core.logging import OriginCheckMiddleware, PublicAccessGuard, RequestLogMiddleware, configure_logging

logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    worker = None
    if settings.workflow_worker:
        from app.core.database import check_database, get_engine
        from app.workflows.worker import Worker

        ok, _ = check_database(settings.database_url, 3)
        if ok:
            worker = Worker(get_engine(settings.database_url), settings, settings.workflow_poll_seconds)
            worker.start()
        else:
            logger.warning("Workflow worker not started: database unavailable")
    app.state.workflow_worker = worker
    yield
    if worker is not None:
        worker.stop()
    dispose_engines()  # close pooled database connections on shutdown


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=f"{settings.app_name} API",
        description="Company management platform with AI employees.",
        version=settings.app_version,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,  # explicit list: "*" is invalid with credentials
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(OriginCheckMiddleware, allowed_origins=settings.allowed_origins)
    app.add_middleware(PublicAccessGuard)
    app.add_middleware(RequestLogMiddleware)

    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        if isinstance(exc, DBAPIError) and not exc.connection_invalidated and "connect" not in str(exc).lower():
            return await unhandled_error(request, exc)
        logger.warning("Database unavailable on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=503, content={"detail": {"code": "database_unavailable", "message": "Database unavailable"}})

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception("Unhandled error on %s %s id=%s", request.method, request.url.path, request_id)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Internal server error", "request_id": request_id}},
        )

    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", tags=["root"], summary="Service information")
    async def root() -> dict:
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "docs": "/api/docs",
            "health": f"{settings.api_prefix}/health",
        }

    logger.info(
        "Starting %s v%s (%s) | database=%s | cors=%s",
        settings.app_name,
        settings.app_version,
        settings.app_env,
        settings.database_url_safe,
        ",".join(settings.allowed_origins),
    )
    return app


app = create_app()
