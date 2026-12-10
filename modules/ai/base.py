"""
Common AI provider interface for Pingpal.

Conversation, memory, approval, and tool execution stay outside providers.
Providers only send/receive messages and report health/errors.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ToolCallRequest:
    name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    call_id: str = ""
    reason: str = ""


@dataclass
class ProviderResponse:
    text: str = ""
    tool_calls: List[ToolCallRequest] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    source: str = "local"  # local | cloud
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    supports_tools: Optional[bool] = None
    raw: Any = None
    metrics: Dict[str, Any] = field(default_factory=dict)
    tools_included: bool = False
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return not self.error_code and (bool(self.text) or bool(self.tool_calls))


@dataclass
class HealthStatus:
    provider: str
    model: str
    reachable: bool
    ready: bool
    status: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    is_paid: bool = False
    source: str = "local"


class AIProvider(ABC):
    """Reusable interface used by the conversation system."""

    name: str = "base"
    is_paid: bool = False
    source: str = "local"

    @abstractmethod
    def chat(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        system_prompt: Optional[str] = None,
    ) -> ProviderResponse:
        """
        Send conversation messages to the model.

        messages: [{role: user|assistant|system, content: str}, ...]
        tools: OpenAI-style function tool definitions (optional)
        system_prompt: Pingpal system instructions
        """
        raise NotImplementedError

    def chat_stream(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        system_prompt: Optional[str] = None,
    ):
        """
        Yield dict events while generating:
          {"type":"token","text":"..."}
          {"type":"done","response": ProviderResponse}
        Default implementation falls back to non-streaming chat.
        """
        response = self.chat(messages=messages, tools=tools, system_prompt=system_prompt)
        if response.text:
            yield {"type": "token", "text": response.text}
        yield {"type": "done", "response": response}

    @abstractmethod
    def health_check(self) -> HealthStatus:
        raise NotImplementedError

    def explain(
        self,
        *,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
    ) -> ProviderResponse:
        """Convenience path for explaining tool results without tools."""
        return self.chat(messages=messages, tools=None, system_prompt=system_prompt)
