"""API v1 router.

Only endpoints backed by real data are exposed. Business modules (departments,
AI employees, projects, ...) get their endpoints in Phase 5, one module at a time.
"""

from fastapi import APIRouter

from app.api.v1 import health, system

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(system.router)
