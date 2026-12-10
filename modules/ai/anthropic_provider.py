"""
Optional Anthropic (Claude) cloud provider.

Never activated unless AI_PROVIDER=anthropic and ALLOW_PAID_PROVIDER=true.
Mirrors OpenAIProvider's structure and gating exactly, so it slots into the
existing provider abstraction with no changes needed elsewhere.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from uuid import uuid4

from config import Config
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse, ToolCallRequest

logger = logging.getLogger(__name__)


class AnthropicProvider(AIProvider):
    name = "anthropic"
    is_paid = True
    source = "cloud"
    supports_vision = True

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        allowed_tool_names: Optional[List[str]] = None,
    ):
        if not Config.ALLOW_PAID_PROVIDER:
            raise RuntimeError(
                "Paid providers are disabled (ALLOW_PAID_PROVIDER=false). "
                "Pingpal will not call Anthropic."
            )
        key = (api_key if api_key is not None else Config.ANTHROPIC_API_KEY or "").strip()
        if not key or key == "your-anthropic-api-key-here":
            raise RuntimeError("Anthropic API key is not configured on the backend.")
        self.model = model or Config.ANTHROPIC_MODEL
        # allowed_tool_names accepted for interface parity with other providers;
        # this provider trusts the tools list passed into chat() directly.
        self._allowed_tool_names = set(allowed_tool_names or [])
        # Lazy import so installs that never use Anthropic don't need the package.
        import anthropic

        self._client = anthropic.Anthropic(
            api_key=key,
            timeout=Config.AI_REQUEST_TIMEOUT,
            max_retries=0,
        )

    def health_check(self) -> HealthStatus:
        if not Config.ALLOW_PAID_PROVIDER:
            return HealthStatus(
                provider=self.name,
                model=self.model,
                reachable=False,
                ready=False,
                status="paid_blocked",
                message=(
                    "Paid cloud AI is disabled. Pingpal is configured for local AI only "
                    "(ALLOW_PAID_PROVIDER=false)."
                ),
                is_paid=True,
                source="cloud",
            )
        return HealthStatus(
            provider=self.name,
            model=self.model,
            reachable=True,
            ready=True,
            status="ready",
            message="Anthropic provider is configured (paid).",
            is_paid=True,
            source="cloud",
        )

    def chat(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        system_prompt: Optional[str] = None,
    ) -> ProviderResponse:
        if not Config.ALLOW_PAID_PROVIDER:
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                source="cloud",
                error_code="paid_blocked",
                error_message=(
                    "Paid cloud AI is disabled. No request was sent to a cloud provider. "
                    "Use the local Ollama provider or enable ALLOW_PAID_PROVIDER explicitly."
                ),
            )

        # Anthropic takes `system` as a top-level param, not a message in the list.
        anthropic_tools = None
        if tools:
            anthropic_tools = [_to_anthropic_tool_schema(t) for t in tools]

        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": Config.MAX_OUTPUT_TOKENS,
            "temperature": Config.AI_TEMPERATURE,
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools

        try:
            if Config.AI_DEV_LOGGING:
                logger.info(
                    "AI provider=anthropic source=cloud model=%s tools=%s",
                    self.model,
                    bool(tools),
                )
            response = self._client.messages.create(**kwargs)

            text_parts: List[str] = []
            tool_calls: List[ToolCallRequest] = []
            for block in response.content or []:
                block_type = getattr(block, "type", None)
                if block_type == "text":
                    text_parts.append(getattr(block, "text", "") or "")
                elif block_type == "tool_use":
                    tool_calls.append(
                        ToolCallRequest(
                            name=getattr(block, "name", ""),
                            arguments=dict(getattr(block, "input", {}) or {}),
                            call_id=getattr(block, "id", None) or str(uuid4()),
                        )
                    )

            return ProviderResponse(
                text="".join(text_parts).strip(),
                tool_calls=tool_calls,
                provider=self.name,
                model=self.model,
                source="cloud",
                supports_tools=True,
                raw=response,
            )
        except Exception as exc:
            logger.error("Anthropic provider error type=%s", type(exc).__name__)
            code, message = classify_error(exc)
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                source="cloud",
                error_code=code,
                error_message=message,
                timed_out=(code == "timeout"),
            )


def classify_error(exc: Exception):
    """Map an SDK exception to (error_code, safe message). Never includes the exception text."""
    kind = type(exc).__name__
    status = getattr(exc, "status_code", None)
    if kind == "APITimeoutError":
        return "timeout", "Claude took too long to answer."
    if kind == "APIConnectionError":
        return "unreachable", "Can't reach Claude. Check the internet connection."
    if kind in ("AuthenticationError", "PermissionDeniedError") or status in (401, 403):
        return "auth_error", "Claude rejected the API key. Check it on the Brain page."
    if kind == "RateLimitError" or status == 429:
        return "rate_limited", "Claude is busy or the account limit was reached."
    if status is not None and status >= 500:
        return "provider_error", "Claude is having a problem right now."
    return "provider_error", "The cloud AI returned an error."


def _to_anthropic_tool_schema(tool: Dict[str, Any]) -> Dict[str, Any]:
    """Convert Pingpal's OpenAI-flat tool schema into Anthropic's tool format.

    Pingpal's PingpalToolRegistry.openai_tools() produces:
        {"type": "function", "name": ..., "description": ..., "parameters": {...}}
    Anthropic expects:
        {"name": ..., "description": ..., "input_schema": {...}}
    """
    return {
        "name": tool.get("name"),
        "description": tool.get("description") or "",
        "input_schema": tool.get("parameters") or {"type": "object", "properties": {}},
    }
