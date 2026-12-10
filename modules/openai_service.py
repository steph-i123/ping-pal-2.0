"""
Compatibility shim.

New code should use modules.ai.create_provider / OllamaProvider.
This module keeps PINGPAL_SYSTEM_INSTRUCTIONS importable for older callers.
"""
from modules.ai.system_prompt import PINGPAL_SYSTEM_INSTRUCTIONS
from modules.ai.factory import create_provider

# Deprecated: prefer create_provider()
class OpenAIService:
    """Thin adapter kept for older imports/tests."""

    def __init__(self, *args, **kwargs):
        self._provider = create_provider()
        self.is_configured = self._provider.health_check().ready
        self.client = None
        self.model = getattr(self._provider, "model", None)

    def create_response(self, *args, **kwargs):
        raise RuntimeError(
            "OpenAIService.create_response is deprecated. "
            "Use modules.ai.create_provider().chat() via ChatHandler."
        )

    @staticmethod
    def extract_text(response):
        return getattr(response, "text", "") or ""

    @staticmethod
    def extract_function_calls(response):
        return getattr(response, "tool_calls", []) or []

    @staticmethod
    def history_to_input_items(history, current_user_message):
        from modules.chat_handler import ChatHandler
        return ChatHandler._history_to_messages(history, current_user_message)


__all__ = ["OpenAIService", "PINGPAL_SYSTEM_INSTRUCTIONS", "create_provider"]
