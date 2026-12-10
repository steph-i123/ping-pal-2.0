"""
Translate and validate commands for the host operating system.
"""
import logging
import re

from config import Config
from modules.os_command_catalog import get_command_for_os, get_entry, normalize_os_key

logger = logging.getLogger(__name__)

ERROR_CODES = {
    "SECURITY_BLOCKED": "Command blocked by security policy",
    "REQUIRES_PASSWORD": "Administrator password required",
    "COMMAND_UNAVAILABLE": "Command not allowed on this operating system",
    "TRANSLATION_FAILED": "Could not translate command for this OS",
    "INVALID_COMMAND": "Invalid or empty command",
}


class CommandTranslator:
    """Normalize cross-platform commands and validate against OS whitelist."""

    def __init__(self, system_commands=None, os_key=None):
        self.system_commands = system_commands
        self.os_key = os_key or self._detect_os_key()
        self.catalog_key = normalize_os_key(self.os_key)

    @staticmethod
    def _detect_os_key():
        import platform
        return platform.system().lower()

    def translate(self, command, description=""):
        """Translate a command or fix_id to a host-OS command."""
        original = (command or "").strip()
        if not original:
            return self._result(
                original, "", False, "INVALID_COMMAND", description=description
            )

        if original.startswith("fix:"):
            fix_id = original[4:].strip()
            resolved = get_command_for_os(fix_id, self.catalog_key)
            if resolved:
                original = resolved
            else:
                return self._result(
                    command, "", False, "TRANSLATION_FAILED",
                    description=description, fix_id=fix_id
                )

        entry = get_entry(original)
        if entry:
            resolved = entry.get(self.catalog_key)
            if resolved:
                original = resolved

        if self.system_commands:
            translated = self.system_commands._normalize_command_for_os(original)
        else:
            translated = self._basic_normalize(original)

        valid, reason = self._is_allowed(translated)

        if not valid:
            return self._result(
                command, translated, False, "COMMAND_UNAVAILABLE",
                description=description, reason=reason
            )

        return self._result(
            command, translated, True, None,
            description=description, translated_from=command if command != translated else None
        )

    def translate_commands(self, commands):
        """Translate a list of {command, description} dicts."""
        if not commands:
            return []
        translated = []
        for item in commands:
            if isinstance(item, str):
                item = {"command": item, "description": ""}
            result = self.translate(
                item.get("command", ""),
                item.get("description", "")
            )
            if result["valid"]:
                translated.append({
                    "command": result["translated"],
                    "description": item.get("description", ""),
                    "original_command": result["original"],
                    "fix_id": item.get("fix_id"),
                    "translated_from": result.get("translated_from"),
                })
            else:
                logger.warning(
                    "Dropped invalid command for %s: %s (%s)",
                    self.catalog_key, result["original"], result["error_code"]
                )
        return translated

    def _basic_normalize(self, command):
        """Minimal normalization when SystemCommands is unavailable."""
        normalized = command.strip().strip("`")
        normalized = re.sub(r"\s+#.*$", "", normalized).strip()
        replacements = {
            "windows": {
                "ifconfig": "ipconfig",
                "ps aux": "tasklist",
                "df -h": "wmic logicaldisk get size,freespace,caption",
            },
            "macos": {
                "systeminfo": "system_profiler SPSoftwareDataType",
                "ipconfig": "ifconfig",
                "tasklist": "ps aux -r | head -20",
                "dir": "ls -la",
            },
            "linux": {
                "systeminfo": "uname -a",
                "ipconfig": "ip addr",
                "tasklist": "ps aux",
                "dir": "ls -la",
            },
        }
        lower = normalized.lower()
        return replacements.get(self.catalog_key, {}).get(lower, normalized)

    def _is_allowed(self, command):
        allowed_lists = {
            "windows": Config.WINDOWS_COMMANDS,
            "macos": Config.MACOS_COMMANDS,
            "linux": Config.LINUX_COMMANDS,
        }
        allowed = allowed_lists.get(self.catalog_key, Config.LINUX_COMMANDS)
        command_lower = command.lower().strip()

        for blocked in Config.BLOCKED_PATTERNS:
            if blocked.lower() in command_lower:
                if "rm -rf" in command_lower and (
                    "~/library/caches" in command_lower
                    or "~/.cache" in command_lower
                    or "%temp%" in command_lower
                ):
                    continue
                return False, f"Blocked pattern: {blocked}"

        for approved in allowed:
            approved_lower = approved.lower()
            if command_lower == approved_lower or command_lower.startswith(approved_lower + " "):
                return True, None

        # NOTE: previously this also allowed (a) any command containing an
        # allowed string as a substring anywhere, and (b) any command whose
        # first word matched the first word of ANY allowed entry. Both were
        # removed: together they let arbitrary arguments ride along with a
        # safe root command (e.g. "del /s /q C:\Users\Documents" was approved
        # because "del ..." appears elsewhere in the whitelist). Only an
        # exact match or a safe prefix-of-a-fully-specific-entry is allowed
        # now. If a legitimate command starts failing here, add its exact,
        # fully-specific form to the whitelist rather than reintroducing a
        # wildcard match.
        return False, "Command not in allowed list"

    def _result(
        self, original, translated, valid, error_code,
        description="", reason=None, fix_id=None, translated_from=None
    ):
        return {
            "original": original,
            "translated": translated or original,
            "valid": valid,
            "error_code": error_code,
            "error_message": ERROR_CODES.get(error_code) if error_code else None,
            "reason": reason,
            "description": description,
            "fix_id": fix_id,
            "translated_from": translated_from,
            "os_key": self.catalog_key,
        }
