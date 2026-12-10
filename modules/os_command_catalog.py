"""
Structured cross-platform command catalog.
Maps fix intents and quick tools to OS-specific commands.
"""

CATALOG = [
    {
        "id": "ping_test",
        "category": "network",
        "label": "Ping Test",
        "icon": "wifi",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "ping google.com -n 5",
        "macos": "ping -c 5 google.com",
        "linux": "ping -c 5 google.com",
    },
    {
        "id": "dns_lookup",
        "category": "network",
        "label": "DNS Lookup",
        "icon": "search",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "nslookup google.com",
        "macos": "nslookup google.com",
        "linux": "nslookup google.com",
    },
    {
        "id": "system_info",
        "category": "system",
        "label": "System Info",
        "icon": "server",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "systeminfo",
        "macos": "system_profiler SPHardwareDataType",
        "linux": "uname -a && lsb_release -a 2>/dev/null || cat /etc/os-release",
    },
    {
        "id": "network_config",
        "category": "network",
        "label": "Network Config",
        "icon": "ethernet",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "ipconfig /all",
        "macos": "scutil --dns",
        "linux": "ip addr",
    },
    {
        "id": "process_check",
        "category": "performance",
        "label": "Running Processes",
        "icon": "list",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "tasklist",
        "macos": "ps aux -r | head -20",
        "linux": "ps aux --sort=-%cpu | head -20",
    },
    {
        "id": "disk_space",
        "category": "storage",
        "label": "Disk Space",
        "icon": "hdd",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "wmic logicaldisk get size,freespace,caption",
        "macos": "df -h",
        "linux": "df -h",
    },
    {
        "id": "clear_temp_files",
        "category": "storage",
        "label": "Clear Temp Files",
        "icon": "trash-alt",
        "quick_action": True,
        "intent": "fix",
        "risk": "low",
        "requires_admin": False,
        "requires_confirmation": True,
        "confirmation_message": (
            "PingPal will clear safe temporary files and user cache only.\n\n"
            "It will NOT delete your documents, downloads, pictures, desktop files, "
            "or login/app data.\n\nContinue?"
        ),
        "windows": "pingpal_clear_temp_files",
        "macos": "pingpal_clear_temp_files",
        "linux": "pingpal_clear_temp_files",
    },
    {
        "id": "directory_listing",
        "category": "system",
        "label": "Directory Listing",
        "icon": "folder",
        "quick_action": True,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "dir",
        "macos": "ls -la",
        "linux": "ls -la",
    },
    {
        "id": "flush_dns",
        "category": "network",
        "label": "Flush DNS",
        "icon": "broom",
        "quick_action": False,
        "intent": "fix",
        "risk": "medium",
        "requires_admin": True,
        "windows": "ipconfig /flushdns",
        "macos": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder",
        "linux": "sudo systemd-resolve --flush-caches 2>/dev/null || sudo systemctl restart systemd-resolved",
        "verify": "ping -c 3 8.8.8.8",
    },
    {
        "id": "renew_ip",
        "category": "network",
        "label": "Renew IP Address",
        "icon": "sync",
        "quick_action": False,
        "intent": "fix",
        "risk": "medium",
        "requires_admin": True,
        "windows": "ipconfig /release && ipconfig /renew",
        "macos": "sudo ifconfig en0 down && sudo ifconfig en0 up",
        "linux": "sudo dhclient -r && sudo dhclient",
    },
    {
        "id": "reset_network",
        "category": "network",
        "label": "Reset Network",
        "icon": "network-wired",
        "quick_action": False,
        "intent": "fix",
        "risk": "high",
        "requires_admin": True,
        "windows": "netsh winsock reset",
        "macos": "sudo networksetup -setairportpower en0 off && sudo networksetup -setairportpower en0 on",
        "linux": "sudo systemctl restart NetworkManager",
    },
    {
        "id": "restart_printer",
        "category": "printer",
        "label": "Restart Print Service",
        "icon": "print",
        "quick_action": False,
        "intent": "fix",
        "risk": "medium",
        "requires_admin": True,
        "windows": "net stop spooler && net start spooler",
        "macos": "sudo killall -HUP cupsd",
        "linux": "sudo systemctl restart cups",
    },
    {
        "id": "clear_user_cache",
        "category": "storage",
        "label": "Clear User Cache",
        "icon": "broom",
        "quick_action": False,
        "intent": "fix",
        "risk": "medium",
        "requires_admin": False,
        "windows": "del /q /f /s %temp%\\*",
        "macos": "rm -rf ~/Library/Caches/com.apple.Safari",
        "linux": "rm -rf ~/.cache/*",
    },
    {
        "id": "free_memory",
        "category": "performance",
        "label": "Free Memory",
        "icon": "memory",
        "quick_action": False,
        "intent": "fix",
        "risk": "medium",
        "requires_admin": True,
        "windows": "echo Memory optimization recommended via Task Manager",
        "macos": "sudo purge",
        "linux": "sudo sync && sudo sysctl vm.drop_caches=3",
    },
    {
        "id": "wifi_power_cycle",
        "category": "network",
        "label": "WiFi Power Cycle",
        "icon": "wifi",
        "quick_action": False,
        "intent": "fix",
        "risk": "medium",
        "requires_admin": True,
        "windows": "netsh wlan disconnect && netsh wlan connect name=\"Wi-Fi\"",
        "macos": "sudo networksetup -setairportpower en0 off && sudo networksetup -setairportpower en0 on",
        "linux": "nmcli radio wifi off && sleep 2 && nmcli radio wifi on",
    },
    {
        "id": "printer_status",
        "category": "printer",
        "label": "Printer Status",
        "icon": "print",
        "quick_action": False,
        "intent": "diagnostic",
        "risk": "low",
        "requires_admin": False,
        "windows": "wmic printer list brief",
        "macos": "lpstat -p -d",
        "linux": "lpstat -p -d",
    },
]

OS_KEY_MAP = {
    "windows": "windows",
    "darwin": "macos",
    "macos": "macos",
    "linux": "linux",
}

OS_LABEL_MAP = {
    "windows": "Windows",
    "darwin": "macOS",
    "macos": "macOS",
    "linux": "Linux",
}


def normalize_os_key(os_type_or_key):
    """Convert OS label or key to catalog key (windows|macos|linux)."""
    if not os_type_or_key:
        return "linux"
    value = str(os_type_or_key).strip().lower()
    if value in OS_KEY_MAP:
        return OS_KEY_MAP[value]
    if "win" in value:
        return "windows"
    if "mac" in value or "darwin" in value:
        return "macos"
    if "linux" in value:
        return "linux"
    return "linux"


def get_entry(entry_id):
    for entry in CATALOG:
        if entry["id"] == entry_id:
            return entry
    return None


def get_command_for_os(entry_id, os_type_or_key):
    entry = get_entry(entry_id)
    if not entry:
        return None
    os_key = normalize_os_key(os_type_or_key)
    return entry.get(os_key)


def get_quick_actions(os_type_or_key):
    os_key = normalize_os_key(os_type_or_key)
    actions = []
    for entry in CATALOG:
        if not entry.get("quick_action"):
            continue
        command = entry.get(os_key)
        if not command:
            continue
        actions.append({
            "id": entry["id"],
            "label": entry["label"],
            "command": command,
            "category": entry["category"],
            "icon": entry.get("icon", "terminal"),
            "description": f"Run {entry['label'].lower()} on this {OS_LABEL_MAP.get(os_key, os_key)} machine",
            "requires_confirmation": entry.get("requires_confirmation", False),
            "confirmation_message": entry.get("confirmation_message", ""),
        })
    return actions


def get_fixes_for_category(category, os_type_or_key, intent="fix"):
    os_key = normalize_os_key(os_type_or_key)
    fixes = []
    for entry in CATALOG:
        if entry.get("category") != category:
            continue
        if intent and entry.get("intent") != intent:
            continue
        command = entry.get(os_key)
        if not command:
            continue
        fixes.append({
            "fix_id": entry["id"],
            "command": command,
            "description": entry["label"],
            "risk": entry.get("risk", "low"),
            "requires_admin": entry.get("requires_admin", False),
        })
    return fixes


def get_catalog_for_os(os_type_or_key):
    os_key = normalize_os_key(os_type_or_key)
    items = []
    for entry in CATALOG:
        command = entry.get(os_key)
        if not command:
            continue
        items.append({
            "id": entry["id"],
            "category": entry["category"],
            "label": entry["label"],
            "command": command,
            "intent": entry.get("intent", "fix"),
            "risk": entry.get("risk", "low"),
            "requires_admin": entry.get("requires_admin", False),
            "quick_action": entry.get("quick_action", False),
            "icon": entry.get("icon", "terminal"),
        })
    return items


def get_prompt_examples(os_type_or_key, limit=12):
    """Compact command examples for GPT system prompts."""
    os_key = normalize_os_key(os_type_or_key)
    label = OS_LABEL_MAP.get(os_key, os_key)
    lines = [f"Allowed {label} commands (use ONLY these patterns):"]
    for entry in CATALOG[:limit]:
        command = entry.get(os_key)
        if command:
            lines.append(f"- {entry['id']}: `{command}` — {entry['label']}")
    return "\n".join(lines)
