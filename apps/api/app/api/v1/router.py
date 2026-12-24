"""API v1 router.

Phase 1 exposes only the health endpoint. The placeholder department, project,
task, AI-employee and workflow endpoints were removed: they returned fake data.
Each module is added back with real storage in its own phase.
"""

from fastapi import APIRouter

from app.api.v1 import health

api_router = APIRouter()
api_router.include_router(health.router)
