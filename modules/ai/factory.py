"""Provider factory — Ollama by default; paid providers never auto-activate."""
from __future__ import annotations

import logging
from typing import List, Optional

from config import Config
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse
from modules.ai.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)

PAID_PROVIDERS = {"openai", "anthropic", "gemini", "groq", "openrouter"}


class DisabledProvider(AIProvider):
    """Used when a paid provider is selected but blocked."""

    name = "disabled"
    is_paid = True
    source = "cloud"

    def __init__(self, requested: str, message: str):
        self.requested = requested
        self.message = message
        self.name = requested

    def health_check(self) -> HealthStatus:
        return HealthStatus(
            provider=self.requested,
            model=Config.AI_MODEL,
            reachable=False,
            ready=False,
            status="paid_blocked",
            message=self.message,
            is_paid=True,
            source="cloud",
        )

    def chat(self, messages, tools=None, system_prompt=None) -> ProviderResponse:
        return ProviderResponse(
            provider=self.requested,
            model=Config.AI_MODEL,
            source="cloud",
            error_code="paid_blocked",
            error_message=self.message,
        )


def _with_offline_fallback(primary: AIProvider, allowed_tool_names: Optional[List[str]]) -> AIProvider:
    """Cloud first; local Ollama only when the cloud can't be reached (AI_FALLBACK_PROVIDER=ollama)."""
    from modules.privacy import ConsentGate

    primary = ConsentGate(primary)
    if (Config.AI_FALLBACK_PROVIDER or "none").strip().lower() != "ollama":
        return primary
    from modules.ai.failover import FailoverProvider

    return FailoverProvider(primary, lambda: OllamaProvider(allowed_tool_names=allowed_tool_names))


def create_provider(
    *,
    provider_name: Optional[str] = None,
    allowed_tool_names: Optional[List[str]] = None,
) -> AIProvider:
    name = (provider_name or Config.AI_PROVIDER or "ollama").strip().lower()
    fallback = (Config.AI_FALLBACK_PROVIDER or "none").strip().lower()

    if name in PAID_PROVIDERS and not Config.ALLOW_PAID_PROVIDER:
        message = (
            f"Paid provider '{name}' is configured but ALLOW_PAID_PROVIDER=false, "
            "so Pingpal will not call it and will not generate cloud charges. "
            "Switch AI_PROVIDER=ollama or explicitly enable paid providers."
        )
        logger.warning(message)
        # Prefer local ollama rather than silently charging
        if fallback == "ollama" or fallback == "none":
            # Do not silently switch to paid; use disabled wrapper that surfaces the message.
            # For default safety: if primary is paid+blocked, try ollama only when fallback=ollama.
            if fallback == "ollama":
                logger.info("Using Ollama because paid provider is blocked and AI_FALLBACK_PROVIDER=ollama")
                return OllamaProvider(allowed_tool_names=allowed_tool_names)
            return DisabledProvider(name, message)

    if name == "ollama":
        return OllamaProvider(allowed_tool_names=allowed_tool_names)

    if name == "openai":
        from modules.ai.openai_provider import OpenAIProvider

        return _with_offline_fallback(OpenAIProvider(allowed_tool_names=allowed_tool_names), allowed_tool_names)

    if name == "anthropic":
        from modules.ai.anthropic_provider import AnthropicProvider

        return _with_offline_fallback(AnthropicProvider(allowed_tool_names=allowed_tool_names), allowed_tool_names)

    if name in {"gemini", "groq", "openrouter"}:
        message = (
            f"Provider '{name}' is reserved for a future release and is not implemented yet. "
            "Use AI_PROVIDER=ollama for local conversational AI."
        )
        return DisabledProvider(name, message)

    logger.warning("Unknown AI_PROVIDER=%s; defaulting to ollama", name)
    return OllamaProvider(allowed_tool_names=allowed_tool_names)


def get_startup_provider_report(allowed_tool_names: Optional[List[str]] = None) -> dict:
    provider = create_provider(allowed_tool_names=allowed_tool_names)
    health = provider.health_check()
    return {
        "configured_provider": Config.AI_PROVIDER,
        "configured_model": Config.AI_MODEL,
        "allow_paid_provider": Config.ALLOW_PAID_PROVIDER,
        "fallback_provider": Config.AI_FALLBACK_PROVIDER,
        "active_provider": provider.name,
        "is_paid": provider.is_paid,
        "source": provider.source,
        "health": {
            "status": health.status,
            "reachable": health.reachable,
            "ready": health.ready,
            "message": health.message,
            "details": health.details,
        },
    }
