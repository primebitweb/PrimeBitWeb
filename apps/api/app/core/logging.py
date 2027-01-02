"""Logging setup and per-request access logging."""

import logging
import logging.config
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("app.request")


def configure_logging(level: str = "INFO") -> None:
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {"format": "%(asctime)s %(levelname)-7s %(name)s | %(message)s"},
            },
            "handlers": {
                "console": {"class": "logging.StreamHandler", "formatter": "default"},
            },
            "root": {"handlers": ["console"], "level": level},
            "loggers": {
                # uvicorn's own access log is replaced by RequestLogMiddleware
                "uvicorn.access": {"level": "WARNING"},
            },
        }
    )


class RequestLogMiddleware(BaseHTTPMiddleware):
    """Adds an X-Request-ID header and logs method, path, status and duration."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            ms = (time.perf_counter() - start) * 1000
            logger.info("%s %s -> %s (%.1f ms) id=%s", request.method, request.url.path, status, ms, request_id)
        response.headers["X-Request-ID"] = request_id
        # Phase 14: safe defaults on every answer — never sniffed, never framed, no referrer, private data not cached
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/v1/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# The website contact form (Phase 11.4) has no session cookie, so a cross-site post is its normal use;
# it checks its own key, origins and limits.
INTAKE_PREFIX = "/api/v1/intake/"


class OriginCheckMiddleware(BaseHTTPMiddleware):
    """CSRF defence for cookie sessions: browsers send an Origin header on cross-site
    requests; state-changing requests from an origin that is not in CORS_ORIGINS are
    rejected. Requests without Origin (curl, server-to-server) are allowed. Together
    with SameSite=Lax cookies this blocks cross-site form posts."""

    def __init__(self, app, allowed_origins: list[str]):
        super().__init__(app)
        self.allowed = {o.rstrip("/").lower() for o in allowed_origins}

    async def dispatch(self, request: Request, call_next) -> Response:
        origin = request.headers.get("origin")
        if (request.method in UNSAFE_METHODS and origin and origin.rstrip("/").lower() not in self.allowed
                and not request.url.path.startswith(INTAKE_PREFIX)):
            logging.getLogger("app.security").warning("Blocked %s %s from origin %s", request.method, request.url.path, origin)
            from starlette.responses import JSONResponse

            return JSONResponse(status_code=403, content={"detail": {"code": "origin_not_allowed", "message": "Origin not allowed"}})
        return await call_next(request)


class PublicAccessGuard(BaseHTTPMiddleware):
    """Tailscale Funnel opens a port to the whole internet and marks those requests with
    `Tailscale-Funnel-Request` (Tailscale removes any copy a visitor sends). Such requests may reach
    only the website form and the health check, so a Funnel pointed at the wrong port or path never
    exposes the system itself."""

    PUBLIC = ("/api/v1/intake/", "/api/v1/health")

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.headers.get("tailscale-funnel-request") and not request.url.path.startswith(self.PUBLIC):
            logging.getLogger("app.security").warning("Blocked public (Funnel) request to %s", request.url.path)
            from starlette.responses import JSONResponse

            return JSONResponse(status_code=403, content={"detail": {"code": "public_access_blocked",
                                                                     "message": "Only the website form is public"}})
        return await call_next(request)
