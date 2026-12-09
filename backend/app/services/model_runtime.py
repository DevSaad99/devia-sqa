"""Build the configured model runtime used by application services."""

from __future__ import annotations

import os

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import Settings, settings
from app.models.openai_compatible import (
    OpenAICompatibleAdapter,
    OpenAICompatibleConfig,
)
from app.models.registry import ProviderRegistry
from app.models.router import candidates_from_registry
from app.services.llm_usage import LLMUsageManager

_KNOWN_KEY_FIELDS = {
    "OPENAI_API_KEY": "openai_api_key",
    "GEMINI_API_KEY": "gemini_api_key",
    "GROQ_API_KEY": "groq_api_key",
    "OPENROUTER_API_KEY": "openrouter_api_key",
}


def build_llm_usage_manager(
    session_factory: async_sessionmaker[AsyncSession],
    app_settings: Settings = settings,
) -> LLMUsageManager:
    """Build adapters from validated config without returning credentials."""
    registry = ProviderRegistry.from_json(
        app_settings.llm_providers_json,
        allow_local=app_settings.app_env in {"development", "test"},
    )
    keys: dict[str, str] = {
        name: getattr(app_settings, field).get_secret_value()
        for name, field in _KNOWN_KEY_FIELDS.items()
    }
    for provider in registry.providers:
        if provider.api_key_env not in keys:
            keys[provider.api_key_env] = os.environ.get(provider.api_key_env, "")

    key_presence = {name: bool(value) for name, value in keys.items()}
    candidates = candidates_from_registry(registry, key_presence)
    adapters = {}
    for provider in registry.providers:
        api_key = keys.get(provider.api_key_env, "")
        if not provider.models or not api_key:
            continue
        for model in provider.models:
            if not model.enabled:
                continue
            adapters[(provider.provider_id, model.model_id)] = OpenAICompatibleAdapter(
                OpenAICompatibleConfig(
                    provider_id=provider.provider_id,
                    base_url=provider.base_url,
                    model_id=model.model_id,
                    api_key=api_key,
                    timeout_seconds=app_settings.llm_operation_timeout_seconds,
                )
            )
    return LLMUsageManager(
        session_factory,
        candidates,
        adapters,
        app_settings=app_settings,
    )
