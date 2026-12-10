"""Pingpal's safety checker.

Claude never runs anything. It only REQUESTS an action. This separate component decides, in plain Python,
whether the request runs now, needs the person's OK first, or is refused. Claude cannot change these rules,
and the person's access choices (modules/access_levels.py) are applied here and nowhere else.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from modules import access_levels, automation

# Small, undoable, low-impact fixes the person may choose to let Pingpal do without asking each time.
AUTO_SAFE_TOOLS = frozenset({"flush_dns_cache", "clear_user_temp_files", "print_test_page"})
# These always ask, whatever the settings say.
ALWAYS_ASK = frozenset({"delete_file", "run_user_command", "close_application", "restart_application",
                        "clear_print_queue", "print_file", "print_text"})


@dataclass
class Decision:
    action: str          # "run" | "ask" | "refuse"
    reason: str = ""
    auto_approved: bool = False


class Sentinel:
    def __init__(self, registry: Any, access=None):
        self.registry = registry
        self._access = access or access_levels.get

    def review(self, call: Dict[str, Any], os_type: str = "") -> Decision:
        name = call.get("name", "")
        args = call.get("arguments") or {}
        if not self.registry.is_allowed(name):
            return Decision("refuse", f"“{name}” is not something Pingpal is allowed to do.")
        if name == "run_automation":
            ok, why = automation.check_script(args.get("language"), args.get("script"), os_type)
            if not ok:
                return Decision("refuse", why)
            if automation.is_read_only(args.get("language"), args.get("script"), bool(args.get("reads_only")), os_type):
                return Decision("run")
            return Decision("ask")
        if not self.registry.requires_approval(name):
            return Decision("run")
        if name in AUTO_SAFE_TOOLS and name not in ALWAYS_ASK and self._access().get("fix_mode") == "auto_safe":
            return Decision("run", "auto-approved by your setting", auto_approved=True)
        return Decision("ask")
