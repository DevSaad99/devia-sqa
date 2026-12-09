"""Version 1 API router."""

from fastapi import APIRouter

from app.api.v1.activity import router as activity_router
from app.api.v1.analysis import router as analysis_router
from app.api.v1.clarifications import router as clarifications_router
from app.api.v1.comparison import router as comparison_router
from app.api.v1.debates import router as debates_router
from app.api.v1.ideas import router as ideas_router
from app.api.v1.improvements import router as improvements_router
from app.api.v1.providers import router as providers_router
from app.api.v1.research import router as research_router
from app.api.v1.rubric import router as rubric_router
from app.schemas.common import API_ERROR_RESPONSES, HealthResponse

router = APIRouter()
router.include_router(ideas_router)
router.include_router(clarifications_router)
router.include_router(analysis_router)
router.include_router(activity_router)
router.include_router(providers_router)
router.include_router(research_router)
router.include_router(comparison_router)
router.include_router(debates_router)
router.include_router(improvements_router)
router.include_router(rubric_router)


@router.get(
    "/health",
    response_model=HealthResponse,
    responses=API_ERROR_RESPONSES,
    tags=["health"],
)
async def versioned_health() -> HealthResponse:
    """Health response used to verify same-origin frontend proxying."""
    return HealthResponse(status="ok", service="devia-api")
