"""
Stage 1 capability split for Pingpal.

AUTO = Pingpal may run it, then verify a real result (measurement or visible change).
DIY  = explain the steps / videos. Do not pretend the tool succeeded.
"""
from __future__ import annotations

from typing import FrozenSet, Iterable, List

# Read-only checks. Proof is the data they return.
AUTO_READ_TOOLS: FrozenSet[str] = frozenset(
    {
        "get_system_info",
        "check_disk_space",
        "check_memory_usage",
        "check_cpu_usage",
        "list_high_resource_processes",
        "check_network_configuration",
        "test_gateway",
        "test_internet_connectivity",
        "test_dns_resolution",
        "run_full_network_diagnostic",
        "check_printer_status",
        "check_print_queue",
        "show_illustration",
        "lookup_contact",
        "search_company_help",
        "list_printers",
        "find_files",
        "get_weather",
        "find_notes",
        "my_day",
        "list_routines",
    }
)

# Light changes. Proof must be more than "the OS accepted the request".
AUTO_MUTATE_TOOLS: FrozenSet[str] = frozenset(
    {
        "clear_user_temp_files",
        "flush_dns_cache",
        "clear_print_queue",
        "restart_application",
        "open_application",
        "open_browser_tab",
        "close_application",
        "run_user_command",
        "set_reminder",
        "draft_email",
        "draft_teams_message",
        "print_test_page",
        "print_file",
        "print_text",
        "open_file",
        "take_screenshot",
        "save_note",
        "save_routine",
        "set_focus",
    }
)

# Keep in the catalog for later, but Stage 1 should not offer them as automatic.
# They usually need admin, disrupt the network, or cannot be verified from Pingpal.
DIY_ONLY_TOOLS: FrozenSet[str] = frozenset(
    {
        "renew_network_lease",
        "restart_print_service",
    }
)

# Categories where the useful next step is DIY after a read-only check.
DIY_AFTER_CHECK_CATEGORIES: FrozenSet[str] = frozenset(
    {
        "audio",
        "bluetooth",
        "display",
        "battery",
        "startup",
        "login",
        "camera",
        "update",
        "peripheral",
    }
)


def is_auto_tool(name: str) -> bool:
    return name in AUTO_READ_TOOLS or name in AUTO_MUTATE_TOOLS


def is_diy_only_tool(name: str) -> bool:
    return name in DIY_ONLY_TOOLS


def filter_auto_tools(names: Iterable[str]) -> List[str]:
    """Keep only Stage-1 tools Pingpal is allowed to run and verify."""
    return [name for name in names if is_auto_tool(name)]
