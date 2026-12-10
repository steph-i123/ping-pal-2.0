"""
Strict structured tool-request adapter for local models without reliable tool calling.

Only accepts a fixed JSON schema. Never executes shell text from the model.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from modules.ai.base import ToolCallRequest

logger = logging.getLogger(__name__)

ALLOWED_RESPONSE_TYPES = {"message", "tool_request"}

TOOL_INSTRUCTION_APPENDIX = """
To request a tool, reply with JSON only:
{"response_type":"tool_request","tool_name":"<name>","arguments":{},"reason":"<short>"}
Otherwise reply in plain text. Never invent tools or shell commands.
"""


class ToolSchemaAdapter:
    """Parse and validate strict tool-request JSON from model text."""

    def __init__(self, allowed_tool_names: Optional[Set[str]] = None):
        self.allowed_tool_names = set(allowed_tool_names or [])

    def set_allowed_tools(self, names: List[str]) -> None:
        self.allowed_tool_names = set(names)

    def extract_json_object(self, text: str) -> Optional[Dict[str, Any]]:
        if not text:
            return None
        cleaned = text.strip()
        # Strip common markdown fences
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
        if fence:
            cleaned = fence.group(1)
        else:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start >= 0 and end > start:
                cleaned = cleaned[start : end + 1]
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    def parse(
        self,
        text: str,
        *,
        allow_retry_hint: bool = False,
    ) -> Tuple[Optional[str], List[ToolCallRequest], Optional[str]]:
        """
        Returns (message_text, tool_calls, validation_error).
        validation_error is set when JSON looks like a tool payload but is invalid.
        """
        data = self.extract_json_object(text)
        if data is None:
            # Plain conversational text
            return (text or "").strip(), [], None

        response_type = data.get("response_type")
        if response_type not in ALLOWED_RESPONSE_TYPES:
            # JSON that is not our schema — treat surrounding text as message if any
            if "tool_name" in data or "command" in data:
                return None, [], "Invalid structured response: unsupported or missing response_type"
            return (text or "").strip(), [], None

        if response_type == "message":
            message = data.get("message")
            if not isinstance(message, str) or not message.strip():
                return None, [], "Invalid message payload: message must be a non-empty string"
            return message.strip(), [], None

        # tool_request
        tool_name = data.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name.strip():
            return None, [], "Invalid tool_request: tool_name must be a string"

        tool_name = tool_name.strip()
        if tool_name not in self.allowed_tool_names:
            return None, [], f"Rejected unknown tool: {tool_name}"

        # Reject shell-style bypass attempts
        for banned_key in ("command", "shell", "script", "powershell", "bash", "cmd"):
            if banned_key in data:
                return None, [], f"Rejected unsafe field in tool_request: {banned_key}"

        arguments = data.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return None, [], "Invalid tool_request: arguments must be an object"

        # Reject nested executable strings that look like shell
        for key, value in arguments.items():
            if isinstance(value, str) and self._looks_like_shell(value):
                return None, [], f"Rejected unsafe argument value for {key}"

        reason = data.get("reason") if isinstance(data.get("reason"), str) else ""
        call = ToolCallRequest(
            name=tool_name,
            arguments=arguments,
            call_id=f"schema_{tool_name}",
            reason=reason.strip(),
        )
        # Prefer reason as visible text when present
        visible = reason.strip()
        return visible, [call], None

    @staticmethod
    def _looks_like_shell(value: str) -> bool:
        lower = value.lower().strip()
        patterns = (
            "rm -",
            "sudo ",
            "powershell",
            "cmd.exe",
            "bash -",
            "/bin/",
            "curl ",
            "wget ",
            "&&",
            "|",
            ";",
        )
        return any(p in lower for p in patterns)

    @staticmethod
    def correction_prompt(error: str) -> str:
        return (
            "Your previous structured response was invalid and was not executed. "
            f"Error: {error}. "
            "Reply again using either plain helpful text, or a corrected JSON object "
            "with response_type message or tool_request and an allowlisted tool_name only."
        )
