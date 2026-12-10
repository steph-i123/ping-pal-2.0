"""
Claude first, local brain when Claude can't be reached.

Wraps a primary (cloud) provider. If a request fails because of the network, a timeout, a
rate limit or a cloud outage, the same request is answered by a local provider (Ollama)
instead, and the wrapper remembers for a short while so the person doesn't wait on a dead
connection for every message.

It deliberately does NOT fall back for configuration problems (a wrong API key, paid AI
switched off): those need to be fixed, not hidden behind a weaker brain.
Safety is unchanged: approvals and the tool registry sit above whichever brain answers.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, Optional

from modules.ai.base import AIProvider, HealthStatus, ProviderResponse

logger = logging.getLogger(__name__)

FALLBACK_CODES = frozenset({"unreachable", "timeout", "provider_error", "rate_limited"})
NO_CLOUD_YET = "consent_required"   # the person hasn't allowed the cloud AI yet: use local, but that is not an outage
COOLDOWN_SECONDS = 60

OFFLINE_NOTE = (
    "\n\n[Offline mode: the main cloud AI cannot be reached, so you are running on a small local model. "
    "Keep answers short, prefer safe read-only checks, and never claim something worked without evidence.]"
)


def text_only(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flatten image blocks so a text-only model never receives content it can't read."""
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            parts, saw_image = [], False
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
                elif isinstance(block, dict) and block.get("type") == "image":
                    saw_image = True
            text = "\n".join(p for p in parts if p)
            if saw_image:
                text += "\n\n[The user attached a picture, but this offline brain cannot view pictures. Ask them to describe it or type any error text.]"
            out.append({**m, "content": text})
        else:
            out.append(m)
    return out


class FailoverProvider(AIProvider):
    def __init__(self, primary: AIProvider, fallback_factory: Callable[[], Optional[AIProvider]],
                 cooldown: float = COOLDOWN_SECONDS, clock: Callable[[], float] = time.monotonic):
        self.primary = primary
        self._factory = fallback_factory
        self._fallback: Optional[AIProvider] = None
        self._cooldown = cooldown
        self._clock = clock
        self._skip_until = 0.0
        self.offline_mode = False
        self.has_fallback = True
        self.last_primary_error: Optional[str] = None

    # The person-facing identity is the main brain's; offline_mode says when it is standing in.
    name = property(lambda self: self.primary.name)
    model = property(lambda self: self.primary.model)
    source = property(lambda self: self.primary.source)
    is_paid = property(lambda self: self.primary.is_paid)
    supports_vision = property(lambda self: bool(getattr(self.primary, "supports_vision", False)))

    def _get_fallback(self) -> Optional[AIProvider]:
        if self._fallback is None:
            try:
                self._fallback = self._factory()
            except Exception:
                logger.warning("Could not set up the offline brain", exc_info=True)
                self._fallback = None
        return self._fallback

    def health_check(self) -> HealthStatus:
        if self.offline_mode:
            fb = self._get_fallback()
            if fb is not None:
                h = fb.health_check()
                h.message = "Offline mode: Pingpal can't reach the internet, so it is giving simpler help. " + (h.message or "")
                return h
        return self.primary.health_check()

    def chat(self, messages, tools=None, system_prompt=None) -> ProviderResponse:
        primary_resp: Optional[ProviderResponse] = None
        now = self._clock()
        if now >= self._skip_until:
            primary_resp = self.primary.chat(messages, tools=tools, system_prompt=system_prompt)
            if primary_resp.error_code == NO_CLOUD_YET:
                fb = self._get_fallback()
                if fb is None:
                    return primary_resp
                self.offline_mode = False
                return fb.chat(text_only(messages), tools=tools, system_prompt=system_prompt)
            if not primary_resp.error_code or primary_resp.error_code not in FALLBACK_CODES:
                self.offline_mode = False
                return primary_resp
            self.last_primary_error = primary_resp.error_code
            self._skip_until = now + self._cooldown
            logger.warning("Primary AI failed (%s); using the offline brain for %ss", primary_resp.error_code, self._cooldown)

        fb = self._get_fallback()
        if fb is None:
            return primary_resp or ProviderResponse(
                provider=self.name, model=self.model, source=self.source,
                error_code="unreachable", error_message="Pingpal can't reach its AI right now. Check your internet connection and try again. The built-in Quick Tools still work.")
        self.offline_mode = True
        resp = fb.chat(text_only(messages), tools=tools, system_prompt=(system_prompt or "") + OFFLINE_NOTE)
        resp.metrics = {**(resp.metrics or {}), "failover": True, "primary_error": self.last_primary_error}
        return resp
