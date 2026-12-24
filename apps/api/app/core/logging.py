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
        return response
