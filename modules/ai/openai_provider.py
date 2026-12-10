"""
Optional OpenAI cloud provider.

Never activated unless AI_PROVIDER=openai and ALLOW_PAID_PROVIDER=true.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from uuid import uuid4

from config import Config
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse, ToolCallRequest
from modules.ai.tool_adapter import ToolSchemaAdapter

logger = logging.getLogger(__name__)


class OpenAIProvider(AIProvider):
    name = "openai"
    is_paid = True
    source = "cloud"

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
                "Pingpal will not call OpenAI."
            )
        key = (api_key if api_key is not None else Config.OPENAI_API_KEY or "").strip()
        if not key or key == "your-openai-api-key-here":
            raise RuntimeError("OpenAI API key is not configured on the backend.")
        self.model = model or Config.AI_MODEL or Config.OPENAI_MODEL
        self.adapter = ToolSchemaAdapter(set(allowed_tool_names or []))
        # Lazy import so unpaid installs do not require a live cloud path
        from openai import OpenAI

        self._client = OpenAI(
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
            message="OpenAI provider is configured (paid).",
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

        openai_messages: List[Dict[str, Any]] = []
        if system_prompt:
            openai_messages.append({"role": "system", "content": system_prompt})
        openai_messages.extend(messages)

        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": openai_messages,
            "max_tokens": Config.MAX_OUTPUT_TOKENS,
            "temperature": Config.AI_TEMPERATURE,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
            self.adapter.set_allowed_tools([t.get("name") for t in tools if t.get("name")])

        try:
            if Config.AI_DEV_LOGGING:
                logger.info(
                    "AI provider=openai source=cloud model=%s tools=%s",
                    self.model,
                    bool(tools),
                )
            response = self._client.chat.completions.create(**kwargs)
            choice = response.choices[0].message
            text = (choice.content or "").strip()
            tool_calls: List[ToolCallRequest] = []
            for call in choice.tool_calls or []:
                tool_calls.append(
                    ToolCallRequest(
                        name=call.function.name,
                        arguments=_parse_args(call.function.arguments),
                        call_id=getattr(call, "id", None) or str(uuid4()),
                    )
                )
            return ProviderResponse(
                text=text,
                tool_calls=tool_calls,
                provider=self.name,
                model=self.model,
                source="cloud",
                supports_tools=True,
                raw=response,
            )
        except Exception as exc:
            logger.error("OpenAI provider error type=%s", type(exc).__name__)
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                source="cloud",
                error_code="provider_error",
                error_message="The configured cloud AI provider returned an error.",
            )


def _parse_args(raw: Any) -> Dict[str, Any]:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    import json

    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}
