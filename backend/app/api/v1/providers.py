"""Provider configuration status endpoint."""

from fastapi import APIRouter, HTTPException

from app.core.settings import settings
from app.models.registry import ProviderRegistry
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.providers import ProviderModelStatus

router = APIRouter(tags=["settings"])


def build_provider_status() -> list[ProviderModelStatus]:
    try:
        registry = ProviderRegistry.from_json(
            settings.llm_providers_json,
            allow_local=settings.app_env in {"development", "test"},
        )
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=503,
            detail="Provider configuration is invalid.",
        ) from None
    secrets = {
        "OPENAI_API_KEY": settings.openai_api_key,
        "GEMINI_API_KEY": settings.gemini_api_key,
        "GROQ_API_KEY": settings.groq_api_key,
        "OPENROUTER_API_KEY": settings.openrouter_api_key,
    }
    return [
        ProviderModelStatus.model_validate(status)
        for status in registry.redacted_status(secrets)
    ]


@router.get(
    "/settings/providers",
    response_model=list[ProviderModelStatus],
    responses=API_ERROR_RESPONSES,
)
async def provider_settings() -> list[ProviderModelStatus]:
    """Return provider/model settings without exposing credential values."""
    return build_provider_status()
