"""
OS profile — single source of truth for host OS capabilities and quick tools.
"""
import platform

from modules.os_command_catalog import (
    get_catalog_for_os,
    get_prompt_examples,
    get_quick_actions,
    normalize_os_key,
    OS_LABEL_MAP,
)
from modules.os_detector import OSDetector


def get_os_profile(os_detector=None):
    """Build a complete OS profile for the machine PingPal is running on."""
    detector = os_detector or OSDetector()
    os_key = detector.system
    os_type = detector.detect_os()
    catalog_key = normalize_os_key(os_key)

    return {
        "os_type": os_type,
        "os_key": os_key,
        "catalog_key": catalog_key,
        "os_label": OS_LABEL_MAP.get(catalog_key, os_type),
        "shell": detector.get_command_shell(),
        "path_separator": detector.get_path_separator(),
        "architecture": platform.machine(),
        "release": detector.release,
        "quick_actions": get_quick_actions(catalog_key),
        "catalog": get_catalog_for_os(catalog_key),
        "prompt_examples": get_prompt_examples(catalog_key),
        "capabilities": {
            "requires_sudo_password": detector.is_macos(),
            "supports_printer_diagnostics": True,
            "supports_network_reset": True,
        },
    }
