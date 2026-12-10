"""
Fix Loop helpers for Pingpal.

Goal: analyze an issue -> recommend the best safe allowlisted tool ->
ask approval -> run -> verify. If rejected, unsafe, or no tool fits,
return detailed DIY steps (no paid AI required).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from modules.knowledge_base import KnowledgeBase
from modules.light_fixes import (
    LIGHT_MUTATING_TOOLS,
    extract_app_name,
    extract_requested_app,
    extract_user_command,
    parse_user_action,
)
from modules.stage1_capabilities import filter_auto_tools, is_diy_only_tool


ISSUE_TOOL_MAP: Dict[str, List[str]] = {
    "slow": [
        "check_memory_usage",
        "check_cpu_usage",
        "list_high_resource_processes",
        "check_disk_space",
        "clear_user_temp_files",
    ],
    "disk": ["check_disk_space", "clear_user_temp_files"],
    "network": [
        "run_full_network_diagnostic",
        "test_internet_connectivity",
        "test_dns_resolution",
        "test_gateway",
        "check_network_configuration",
        "flush_dns_cache",
    ],
    "dns": ["test_dns_resolution", "flush_dns_cache", "test_internet_connectivity"],
    "wifi": [
        "check_network_configuration",
        "test_gateway",
        "test_internet_connectivity",
        "flush_dns_cache",
    ],
    "printer": [
        "check_printer_status",
        "check_print_queue",
        "clear_print_queue",
    ],
    "frozen_app": ["list_high_resource_processes", "restart_application"],
    "launch_app": ["open_application"],
    "new_window": ["open_application"],
    "open_tab": ["open_browser_tab"],
    "close_app": ["close_application"],
    "run_command": ["run_user_command"],
    "peripheral": ["get_system_info", "list_high_resource_processes"],
    "junk": ["clear_user_temp_files", "check_disk_space"],
    "overheat": ["check_cpu_usage", "list_high_resource_processes", "check_memory_usage"],
    "audio": ["get_system_info", "list_high_resource_processes"],
    "bluetooth": ["get_system_info", "check_network_configuration"],
    "display": ["get_system_info", "check_memory_usage", "list_high_resource_processes"],
    "battery": ["get_system_info", "check_cpu_usage"],
    "startup": ["list_high_resource_processes", "check_memory_usage", "check_disk_space"],
    "browser": ["check_memory_usage", "restart_application", "check_disk_space", "clear_user_temp_files"],
    "update": ["get_system_info", "check_disk_space"],
    "login": ["get_system_info"],
    "crash": [
        "check_memory_usage",
        "check_disk_space",
        "list_high_resource_processes",
        "check_cpu_usage",
    ],
    "camera": ["get_system_info"],
    "generic": ["get_system_info", "check_disk_space", "check_memory_usage"],
}

_CATEGORY_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("junk", re.compile(r"\b(junk|temp|temporary|cache|clean\s*up|clear\s+the\s+junk)\b", re.I)),
    ("disk", re.compile(r"\b(disk|storage|drive\s+full|out\s+of\s+space|ssd|hard\s+drive)\b", re.I)),
    ("printer", re.compile(r"\b(print|printer|spooler|cups|toner|paper\s+jam|offline)\b", re.I)),
    ("dns", re.compile(r"\b(dns|flush\s+dns|name\s+resolution|can'?t\s+resolve)\b", re.I)),
    ("wifi", re.compile(r"\b(wifi|wi-?fi|wireless|ssid)\b", re.I)),
    (
        "network",
        re.compile(
            r"\b(internet|network|online|offline|gateway|ethernet|"
            r"works?\s+on\s+(my\s+)?phone|no\s+connection|can'?t\s+connect)\b",
            re.I,
        ),
    ),
    ("overheat", re.compile(r"\b(fan|hot|overheat|thermal|loud\s+fan)\b", re.I)),
    (
        "audio",
        re.compile(
            r"\b(sound|audio|speaker|headphone|mute|volume|microphone|mic\b|no\s+sound)\b",
            re.I,
        ),
    ),
    ("bluetooth", re.compile(r"\b(bluetooth|airpods|bt\s+device)\b", re.I)),
    (
        "peripheral",
        re.compile(
            r"\b(usb\s+(device|port|hub|drive|stick)|external\s+(drive|disk|hdd|ssd)|"
            r"scanner|card\s+reader)\b|"
            r"\b(wired\s+)?(mouse|keyboard)\b.{0,32}\b(not|won'?t|isn'?t|dead|disconnect)",
            re.I,
        ),
    ),
    (
        "display",
        re.compile(
            r"\b(screen|display|monitor|resolution|black\s+screen|blank\s+screen|"
            r"flicker|brightness|external\s+display|hdmi)\b",
            re.I,
        ),
    ),
    ("battery", re.compile(r"\b(battery|charg(e|ing)|power\s+drain|won'?t\s+charge)\b", re.I)),
    (
        "startup",
        re.compile(
            r"\b(won'?t\s+(boot|start|turn\s+on)|startup|boot\s+loop|login\s+loop|"
            r"stuck\s+on\s+(boot|startup|apple\s+logo|windows\s+logo))\b",
            re.I,
        ),
    ),
    (
        "browser",
        re.compile(
            r"\b(chrome|safari|firefox|edge|browser).*\b(slow|crash|hang|freez)|"
            r"\b(tabs?\s+keep|browser\s+(is\s+)?(slow|crash|freez))",
            re.I,
        ),
    ),
    ("update", re.compile(r"\b(update|upgrade|patch).*\b(fail|stuck|error)|windows\s+update|software\s+update\b", re.I)),
    (
        "login",
        re.compile(
            r"\b(can'?t\s+log\s*in|password|locked\s+out|forgot\s+password|"
            r"sign[- ]?in|authentication)\b",
            re.I,
        ),
    ),
    (
        "crash",
        re.compile(
            r"\b(crash|crashed|blue\s+screen|bsod|kernel\s+panic|force\s+quit|"
            r"unexpectedly\s+quit|keeps?\s+restarting)\b",
            re.I,
        ),
    ),
    ("camera", re.compile(r"\b(camera|webcam|facetime).*\b(not|won'?t|work)|no\s+camera\b", re.I)),
    (
        "slow",
        re.compile(
            r"\b(slow|sluggish|lag|freez|frozen|hang|mad\s+slow|high\s+cpu|high\s+memory|"
            r"uses?\s+too\s+much|performance)\b",
            re.I,
        ),
    ),
]

# Map KB issue title keywords → FixLoop category (broader than demos)
_KB_TO_CATEGORY: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"slow|freez|crash|performance|startup|boot", re.I), "slow"),
    (re.compile(r"internet|wifi|wi-?fi|network|dns|ethernet", re.I), "network"),
    (re.compile(r"print", re.I), "printer"),
    (re.compile(r"usb|scanner|external drive|keyboard|mouse", re.I), "peripheral"),
    (re.compile(r"space|disk|storage|full", re.I), "disk"),
    (re.compile(r"sound|audio|speaker|headphone|mic", re.I), "audio"),
    (re.compile(r"bluetooth", re.I), "bluetooth"),
    (re.compile(r"screen|display|monitor|resolution", re.I), "display"),
    (re.compile(r"battery|charg", re.I), "battery"),
    (re.compile(r"browser|chrome|safari|firefox", re.I), "browser"),
    (re.compile(r"update|upgrade", re.I), "update"),
    (re.compile(r"password|login|sign.?in", re.I), "login"),
    (re.compile(r"camera|webcam", re.I), "camera"),
    (re.compile(r"overheat|fan|hot", re.I), "overheat"),
]

DIY_GUIDES: Dict[str, Dict[str, Any]] = {
    "slow": {
        "title": "Computer feels slow",
        "steps": [
            "Save your work and restart the computer — this clears stuck apps and frees memory.",
            "After restart, open only the apps you need. Close browser tabs you are not using.",
            "Check Activity Monitor (Mac) or Task Manager (Windows) for anything using high CPU or memory, and quit it if it is safe to close.",
            "Free disk space: empty Trash/Recycle Bin and remove large downloads you no longer need.",
            "Install pending system updates, then restart again.",
            "If it is still slow only in one app (for example Chrome), update or reinstall that app.",
        ],
        "quick_tools": ["Disk Space", "Clear Temp Files"],
    },
    "disk": {
        "title": "Low disk space",
        "steps": [
            "Empty Trash / Recycle Bin.",
            "Delete or move large files from Downloads and Desktop to an external drive or cloud storage.",
            "Uninstall apps you do not use.",
            "Clear browser downloads and old installers (.dmg / .exe / .pkg).",
            "On Mac: Apple menu → System Settings → General → Storage to see what is using space.",
            "On Windows: Settings → System → Storage → Temporary files, then remove safe temporary items.",
        ],
        "quick_tools": ["Disk Space", "Clear Temp Files"],
    },
    "network": {
        "title": "Internet / network problems",
        "steps": [
            "Confirm whether other devices (phone/tablet) can reach the internet on the same Wi-Fi.",
            "Toggle Wi-Fi off and on, or unplug/replug the Ethernet cable.",
            "Restart the router/modem: unplug power for 30 seconds, then plug it back in and wait 2 minutes.",
            "Forget this Wi-Fi network and reconnect with the password.",
            "Try a known website and a different browser to see if only one site or app fails.",
            "If only this computer fails, flush DNS from Pingpal, then reboot. Renewing the network lease is a DIY step in System Settings if that still fails.",
        ],
        "quick_tools": ["Network Config", "Ping Test", "Flush DNS"],
    },
    "wifi": {
        "title": "Wi-Fi problems",
        "steps": [
            "Move closer to the router and remove thick walls if possible.",
            "Turn Wi-Fi off and on on this computer.",
            "Forget the network and join again.",
            "Restart the router, then reconnect.",
            "Check that you are on the correct network name (not a guest or neighbor network).",
            "If Wi-Fi works on your phone but not this computer, flush DNS in Pingpal, then turn Wi-Fi off and on. Renewing the DHCP lease is a DIY step if that still fails.",
        ],
        "quick_tools": ["Network Config", "Ping Test"],
    },
    "dns": {
        "title": "DNS / website name lookup problems",
        "steps": [
            "Flush the DNS cache (Pingpal Quick Tool: Flush DNS), then try the website again.",
            "Restart the computer.",
            "Try opening the site by another browser or in a private/incognito window.",
            "Temporarily switch DNS to a public resolver (for example 1.1.1.1 or 8.8.8.8) in network settings, then test again.",
            "If only one website fails, the site itself may be down.",
        ],
        "quick_tools": ["Flush DNS", "DNS Lookup", "Ping Test"],
    },
    "printer": {
        "title": "Printer issues",
        "steps": [
            "Confirm the printer is powered on and shows no error lights or paper jams.",
            "Check the cable (USB) or that the printer and computer are on the same Wi-Fi network.",
            "Cancel stuck jobs in the print queue, then try a test page from the printer's own menu.",
            "Remove and re-add the printer in system settings.",
            "Restart the print service yourself (or reboot the computer and printer) if the queue keeps sticking — Pingpal will not restart CUPS/spooler in Stage 1.",
            "Update or reinstall the printer driver from the manufacturer's site if it still fails.",
        ],
        "quick_tools": [],
    },
    "frozen_app": {
        "title": "A frozen or not-responding app",
        "steps": [
            "Save work in other apps if you can — do not force-shut the whole computer yet.",
            "Force-quit only that app: on Mac use Command-Option-Esc; on Windows use Ctrl-Shift-Esc (Task Manager) → End task.",
            "Open the app again. If it asks to restore windows, try that once.",
            "If it freezes again immediately, restart the computer once, then open only that app.",
            "Update the app, or reinstall it if the freeze started after an update.",
            "If a document is corrupt, try opening a new blank file to see whether the app itself is healthy.",
        ],
        "quick_tools": [],
    },
    "launch_app": {
        "title": "Open an app",
        "steps": [
            "On Mac: Spotlight (Command-Space), type the app name, press Return.",
            "On Windows: press the Windows key, type the app name, press Enter.",
            "On Linux: open the app menu and search for the name.",
            "If it does not appear, check Applications / Start menu — the name may be slightly different.",
        ],
        "quick_tools": [],
    },
    "new_window": {
        "title": "Open a new window",
        "steps": [
            "Bring the app to the front (click its Dock / taskbar icon).",
            "On Mac: Command-N. On Windows/Linux: Ctrl-N.",
            "If that opens a new document instead of a window, use File → New Window from the app menu.",
        ],
        "quick_tools": [],
    },
    "open_tab": {
        "title": "Open a browser tab",
        "steps": [
            "Open your browser, then Command-T (Mac) or Ctrl-T (Windows/Linux) for a new tab.",
            "Paste the address in the bar, or search from the new tab.",
            "If a specific browser should open, launch that app first, then use a new tab there.",
        ],
        "quick_tools": [],
    },
    "close_app": {
        "title": "Close an app or window",
        "steps": [
            "To close one window: Command-W (Mac) or Ctrl-W (Windows/Linux), or click the window close button.",
            "To quit the whole app: Command-Q (Mac) or Alt-F4 / File → Exit (Windows).",
            "If it is frozen, use Force Quit (Mac: Command-Option-Esc) or Task Manager (Windows: Ctrl-Shift-Esc).",
        ],
        "quick_tools": [],
    },
    "run_command": {
        "title": "Run a diagnostic command yourself",
        "steps": [
            "Open Terminal (Mac/Linux) or Command Prompt / PowerShell (Windows).",
            "Paste the command you wanted Pingpal to run.",
            "Read the output; if it errors, tell Pingpal the exact message.",
            "Pingpal will not run destructive or admin commands in Stage 1.",
        ],
        "quick_tools": [],
    },
    "peripheral": {
        "title": "USB / accessory not working",
        "steps": [
            "Unplug the device, wait 10 seconds, then plug it into a different port (directly into the computer, not a hub).",
            "Try a different cable if you have one. Skip damaged or charge-only cables for data devices.",
            "On Mac: Apple menu → System Settings → check the device appears. On Windows: Device Manager → look for a yellow warning.",
            "Restart the computer with the device unplugged, then plug it in after login.",
            "For printers, also clear the print queue and confirm the device is powered on.",
            "If it still never appears, the port, cable, or device hardware may need replacement — not a software reset.",
        ],
        "quick_tools": ["System Info"],
    },
    "junk": {
        "title": "Clear temporary / junk files",
        "steps": [
            "Use Pingpal's Clear Temp Files Quick Tool (safe user temp only).",
            "Empty Trash / Recycle Bin afterward.",
            "In your browser, clear cached images/files if you want extra space (this signs you out of some sites).",
            "Avoid deleting unknown folders in Library or Windows system directories.",
            "Run Disk Space afterward to confirm free space increased.",
        ],
        "quick_tools": ["Clear Temp Files", "Disk Space"],
    },
    "overheat": {
        "title": "Hot laptop / loud fans",
        "steps": [
            "Place the laptop on a hard flat surface (not a bed or blanket).",
            "Quit heavy apps (video calls, games, many Chrome tabs) and check Activity Monitor / Task Manager.",
            "Update macOS/Windows and restart.",
            "Blow dust from vents carefully; do not block air intakes.",
            "If fans stay loud at idle after a restart, note whether it happens only on charger or always — that helps diagnosis.",
        ],
        "quick_tools": [],
    },
    "audio": {
        "title": "No sound / audio problems",
        "steps": [
            "Check the volume and that the device is not muted (also check physical mute keys).",
            "Confirm the correct output device is selected (speakers vs headphones vs HDMI).",
            "Unplug and replug headphones / USB audio; try a different port if available.",
            "Quit apps that might lock the microphone or speakers, then reopen Settings → Sound.",
            "Restart the computer, then test with a known video or system sound.",
            "On Mac: check Audio MIDI Setup. On Windows: run the audio troubleshooter in Settings.",
        ],
        "quick_tools": ["System Info"],
    },
    "bluetooth": {
        "title": "Bluetooth device problems",
        "steps": [
            "Toggle Bluetooth off and on.",
            "Put the device in pairing mode and forget/re-add it in Bluetooth settings.",
            "Charge the device and move closer (within a few meters, fewer walls).",
            "Turn off other crowded 2.4 GHz devices briefly to test interference.",
            "Restart the computer and the Bluetooth device.",
            "Update OS / Bluetooth drivers, then try pairing again.",
        ],
        "quick_tools": ["System Info"],
    },
    "display": {
        "title": "Screen / display problems",
        "steps": [
            "Try a different cable / port if using an external monitor.",
            "Adjust brightness and check Night Shift / blue-light filters are not confusing you.",
            "On Mac: System Settings → Displays → gather windows / detect displays.",
            "On Windows: Win+P to cycle projection modes (PC screen only / Extend / Duplicate).",
            "Restart the computer. If the screen stays black, try an external monitor or safe mode.",
            "Note whether the issue is black screen, flicker, wrong resolution, or no signal — that changes the fix.",
        ],
        "quick_tools": ["System Info"],
    },
    "battery": {
        "title": "Battery / charging problems",
        "steps": [
            "Confirm the charger and cable are firmly connected; try another cable/outlet if you have one.",
            "Remove thick cases that block MagSafe / USB-C seating.",
            "Check System Settings / Power for battery health and unusual drain apps.",
            "Quit heavy apps and lower brightness; see if drain slows.",
            "Restart the computer. On Windows, try a different USB-C port.",
            "If the battery will not charge at all after cable swaps, it may need hardware service.",
        ],
        "quick_tools": ["System Info"],
    },
    "startup": {
        "title": "Won't start / stuck on boot",
        "steps": [
            "Force shut down (hold power 10 seconds), wait 20 seconds, then power on again.",
            "Disconnect extras (USB hubs, docks, external drives) and try again.",
            "On Mac: try Safe Mode (hold Shift while starting). On Windows: interrupt boot twice to reach Recovery.",
            "Check whether the issue started after an update — roll back or finish the update from Recovery if offered.",
            "If you hear fans but see a black screen, try an external display.",
            "If nothing appears after several tries, seek hardware diagnostics from Apple/PC support.",
        ],
        "quick_tools": [],
    },
    "browser": {
        "title": "Browser slow or crashing",
        "steps": [
            "Quit the browser fully and reopen with fewer tabs.",
            "Disable recently added extensions one by one.",
            "Clear cached images/files (not necessarily passwords) in browser settings.",
            "Try a private/incognito window — if that works, an extension or profile is likely at fault.",
            "Update the browser, then restart the computer.",
            "Free disk space and memory if the whole machine feels heavy too.",
        ],
        "quick_tools": ["Disk Space", "Clear Temp Files"],
    },
    "update": {
        "title": "Update stuck or failing",
        "steps": [
            "Connect to reliable power and Wi-Fi; free at least a few GB of disk space.",
            "Restart and retry the update.",
            "Pause other downloads/VPNs that may interrupt the update.",
            "On Mac: Software Update again after reboot. On Windows: Windows Update → Check for updates; run Update Troubleshooter if offered.",
            "If a specific error code appears, write it down — that unlocks the exact fix.",
            "As a last resort, download the update installer from the vendor site when available.",
        ],
        "quick_tools": ["Disk Space", "System Info"],
    },
    "login": {
        "title": "Login / password problems",
        "steps": [
            "Confirm Caps Lock is off and you are using the correct account / keyboard layout.",
            "If this is a work or school account, reset via your organization's portal — Pingpal cannot reset those passwords.",
            "On a personal Mac: use Recovery → Reset Password if you have the Apple ID linked.",
            "On Windows: use the account recovery options on the sign-in screen when shown.",
            "Do not share your password with Pingpal or anyone claiming to “fix login remotely.”",
            "If you are locked out after too many tries, wait for the cooldown, then try again carefully.",
        ],
        "quick_tools": [],
    },
    "crash": {
        "title": "Crashes / unexpected quits",
        "steps": [
            "Note whether one app crashes or the whole computer restarts.",
            "Update that app and the operating system, then restart.",
            "Check free disk space and memory — both full states cause crashes.",
            "Quit other heavy apps and retry.",
            "On Mac: Console / crash reports for the app. On Windows: Reliability Monitor or Event Viewer.",
            "If crashes started after a new peripheral or driver, disconnect it and test again.",
        ],
        "quick_tools": ["Disk Space", "Running Processes"],
    },
    "camera": {
        "title": "Camera / webcam not working",
        "steps": [
            "Confirm no physical shutter/cover is closed.",
            "Quit apps that might hold the camera (Zoom, Teams, Photo Booth), then reopen one test app.",
            "Check Privacy settings: Camera permission must be allowed for that app.",
            "Unplug/replug USB webcams; try another port or cable.",
            "Restart the computer and retest.",
            "Update or reinstall the camera driver / app if it still fails.",
        ],
        "quick_tools": ["System Info"],
    },
    "generic": {
        "title": "General troubleshooting",
        "steps": [
            "Restart the computer and try the same action again.",
            "Write down the exact error message or what happens (and when it started).",
            "Check for system updates and install them.",
            "Try the same task after closing other apps.",
            "If a specific device is involved (printer, Wi-Fi, monitor, headphones), power-cycle that device too.",
            "Use Pingpal Quick Tools for Disk Space, Network, or System Info if those areas seem related.",
        ],
        "quick_tools": ["Disk Space", "Network Config", "System Info"],
    },
}

TOOL_REASONS: Dict[str, str] = {
    "check_disk_space": "Checking free disk space shows whether a full drive is slowing things down.",
    "check_memory_usage": "Checking memory usage shows whether RAM is nearly exhausted.",
    "check_cpu_usage": "Checking CPU usage shows whether something is overworking the processor.",
    "list_high_resource_processes": "Listing heavy processes identifies apps consuming CPU or memory.",
    "run_full_network_diagnostic": "A full network check tests gateway, DNS, and internet reachability.",
    "test_internet_connectivity": "This checks whether this computer can reach the public internet.",
    "test_dns_resolution": "This checks whether website names can be translated into addresses.",
    "test_gateway": "This checks whether your router/gateway responds on the local network.",
    "check_network_configuration": "This reads local IP and interface settings without changing them.",
    "flush_dns_cache": "Flushing DNS clears bad cached lookups and may restore browsing.",
    "renew_network_lease": "Renewing the network lease requests a fresh IP from the router.",
    "clear_user_temp_files": "Clearing user temp files can free space without deleting personal documents.",
    "check_printer_status": "This lists printers known to the OS and their status.",
    "check_print_queue": "This checks for stuck print jobs.",
    "clear_print_queue": "Clearing the print queue cancels stuck jobs without uninstalling the printer.",
    "restart_print_service": "Restarting the print service can clear a stuck spooler.",
    "restart_application": "Restarting that user app is a light, reversible fix when it is frozen.",
    "open_application": "Opening the app you named is a light Stage-1 action.",
    "close_application": "Closing the app or window you named is a light Stage-1 action.",
    "open_browser_tab": "I can open a new tab or the page you named in your browser.",
    "run_user_command": "I can run the diagnostic command you typed — after you approve it.",
    "draft_email": "I can open an email draft for you to review — I never send it.",
    "draft_teams_message": "I can open a Teams chat with your message filled in — I never send it.",
    "set_reminder": "I'll save this reminder in Pingpal. It pops up while Pingpal is running.",
    "print_test_page": "A test page shows whether this computer can actually print.",
    "list_printers": "This lists the printers set up on this computer.",
    "print_file": "I'll send that file to your printer. I can't take it back once it's sent.",
    "print_text": "I'll send that text to your printer. I can't take it back once it's sent.",
    "find_files": "I'll look for that by file name in your Documents, Downloads, Desktop and Pictures. I don't read inside your files.",
    "open_file": "I'll open that file in its usual app.",
    "get_weather": "I'll look up the weather. Only the city name is sent to the weather service.",
    "save_note": "I'll save this note in Pingpal on your computer.",
    "find_notes": "I'll look through the notes you saved.",
    "my_day": "I'll check your reminders, any heads-ups about this computer, and the weather if you saved a city.",
    "list_routines": "I'll look at your saved routines.",
    "save_routine": "I'll save this routine in Pingpal on your computer.",
    "set_focus": "I'll hold your reminders back for that long. You can end it any time.",
    "get_system_info": "Basic system info helps confirm OS and hardware context.",
}

# Categories where a safe check is usually enough — do not interview first.
_ACT_FIRST_CATEGORIES = frozenset(
    {
        "slow",
        "disk",
        "junk",
        "dns",
        "wifi",
        "overheat",
        "printer",
        "frozen_app",
        "launch_app",
        "new_window",
        "open_tab",
        "close_app",
        "run_command",
        "peripheral",
        "audio",
        "bluetooth",
        "display",
        "battery",
        "browser",
        "crash",
        "camera",
        "update",
    }
)

_EXPLICIT_ACTION = re.compile(
    r"\b("
    r"check|scan|diagnose|run\s+(a\s+)?(test|check|scan)|"
    r"flush\s+dns|clear\s+(temp|junk|cache|print\s+queue)|renew\s+(ip|lease|network)|"
    r"restart|force.?quit|"
    r"open|launch|close|quit|bring\s+up|fire\s+up|start(\s+up)?|"
    r"new\s+(tab|window)|"
    r"run\s+`|"
    r"fix|repair|can\s+u\s+(check|fix|run)|could\s+you\s+(check|fix|run)"
    r")\b",
    re.I,
)

_VAGUE_ONLY = re.compile(
    r"^\s*("
    r"help(\s+me)?|fix(\s+it)?|broken|something('?s|\s+is)?\s+wrong|"
    r"(my\s+)?(computer|pc|laptop|mac)\s+(is\s+)?(broken|weird|acting\s+up)|"
    r"it\s+(won'?t|doesn'?t|dont)\s+work|not\s+working|issue|problem|"
    r"this\s+(thing|computer)\s+(sucks|is\s+borked)|idk|dunno"
    r")[\s.!?]*$",
    re.I,
)

_GREETING_ONLY = re.compile(
    r"^\s*("
    r"hi|hello|hey|hiya|yo|howdy|"
    r"good\s+(morning|afternoon|evening)|"
    r"what'?s\s+up|sup"
    r")[\s,!?.]*$",
    re.I,
)

_CASUAL_ONLY = re.compile(
    r"^\s*("
    r"thanks|thank\s+you|thx|ty|appreciate\s+it|"
    r"ok|okay|cool|great|awesome|perfect|got\s+it|sounds\s+good|"
    r"bye|goodbye|see\s+you|later|"
    r"lol|haha|nice|sweet"
    r")[\s,!?.]*$",
    re.I,
)

_VAGUE_SIGNAL = re.compile(
    r"\b("
    r"something('?s|\s+is)?\s+wrong|acting\s+up|weird|borked|"
    r"not\s+sure|idk|dunno|help\s+me|issue|problem\b(?!\s+with\s+\w)"
    r")\b",
    re.I,
)

_NETWORK_BRANCH_NEEDED = re.compile(
    r"\b("
    r"can'?t\s+connect|cannot\s+connect|won'?t\s+connect|"
    r"connection\s+(issue|problem|failed)|keeps?\s+disconnect"
    r")\b",
    re.I,
)

_NETWORK_HAS_CONTEXT = re.compile(
    r"\b("
    r"wifi|wi-?fi|ethernet|internet|dns|router|gateway|"
    r"phone|websites?|browser|offline|online"
    r")\b",
    re.I,
)

_PRINTER_BRANCH_NEEDED = re.compile(
    r"\b(print(er|ing)?\s+(issue|problem|trouble)|can'?t\s+print)\b",
    re.I,
)

_PRINTER_HAS_CONTEXT = re.compile(
    r"\b(offline|queue|jam|toner|usb|wifi|wi-?fi|spooler|nothing\s+comes\s+out)\b",
    re.I,
)

_INFO_QUESTION = re.compile(
    r"^\s*("
    r"what\s+is|what'?s|whats|how\s+do\s+i|how\s+to|explain|why\s+does|"
    r"can\s+i\s+use|should\s+i|difference\s+between|tell\s+me\s+about"
    r")\b",
    re.I,
)

# Model interview fluff to drop when we should act, not quiz the user.
_INTERVIEW_LEAD = re.compile(
    r"(?is)^(?:i'?d be happy to help[^.]*\.\s*)?"
    r"(?:to start,?\s*)?(?:i'?ll ask|let me ask|a few questions|before we (?:start|begin))"
    r".*$"
)
_NUMBERED_QUESTION_BLOCK = re.compile(
    r"(?ms)(?:^|\n)\s*(?:\d+[\.\)]\s+|[-*]\s+).*(?:\?|:).*$"
)
_RAW_TOOL_JSON = re.compile(
    r"\{[^{}]*\"response_type\"\s*:\s*\"tool_request\"[^{}]*\}\s*",
    re.I,
)


_FREEZE_WORDS = re.compile(
    r"\b("
    r"not\s+responding|isn'?t\s+responding|unresponsive|force.?quit|"
    r"froze|frozen|freez(?:e|es|ing)|hang(?:s|ing)?|hung|"
    r"beach\s*ball|rainbow\s+wheel|spinning\s+wheel"
    r")\b",
    re.I,
)
_GENERIC_APP_WORD = re.compile(r"\b(apps?|application|program|software)\b", re.I)
_RESTART_WHOLE_MACHINE = re.compile(
    r"\b(restart|reboot|shut\s*down)\s+(my\s+)?(computer|pc|laptop|macbook|mac|machine)\b",
    re.I,
)
_RESTART_NAMED_APP = re.compile(
    r"\b(restart|force.?quit|kill|quit|close)\b",
    re.I,
)


def _looks_like_frozen_app(text: str) -> bool:
    """True when a user app is stuck — not when the whole computer is frozen."""
    if _RESTART_WHOLE_MACHINE.search(text):
        return False
    named = extract_app_name(text)
    if named and _RESTART_NAMED_APP.search(text):
        return True
    if not _FREEZE_WORDS.search(text):
        return False
    if named:
        return True
    if _GENERIC_APP_WORD.search(text):
        return True
    return False


class FixLoop:
    """Deterministic issue->tool->DIY->verify helpers (no paid API)."""

    @staticmethod
    def classify_issue(message: str, active_issue: Optional[str] = None) -> str:
        text = f"{message or ''} {active_issue or ''}".strip()
        if not text:
            return "generic"
        action = parse_user_action(message or "")
        if not action.get("kind") and active_issue and len((message or "").split()) <= 4:
            action = parse_user_action(active_issue)
        kind = action.get("kind")
        if kind == "run_command":
            return "run_command"
        if kind == "open_tab":
            return "open_tab"
        if kind == "new_window":
            return "new_window"
        if kind in ("close", "close_window"):
            return "close_app"
        if kind == "launch":
            return "launch_app"
        if kind == "restart" or _looks_like_frozen_app(text):
            return "frozen_app"
        for category, pattern in _CATEGORY_PATTERNS:
            if pattern.search(text):
                return category
        matches = KnowledgeBase.find_similar_issues(text)
        if matches:
            key = matches[0].get("issue", "")
            for pattern, category in _KB_TO_CATEGORY:
                if pattern.search(key):
                    return category
        return "generic"

    @staticmethod
    def assess_clarification(
        message: str,
        *,
        active_issue: Optional[str] = None,
        completed: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Decide whether Pingpal should act, ask, or ask briefly then still offer a check.

        Returns:
          mode: "act" | "ask" | "ask_then_act"
          max_questions: 0–2
          questions: up to 2 short suggested questions
          category: issue category
          reason: short internal reason
        """
        text = (message or "").strip()
        category = FixLoop.classify_issue(text, active_issue)
        completed = completed or []

        # Social openers — never start a troubleshooting interview
        if _GREETING_ONLY.match(text):
            return {
                "mode": "chat",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "greeting",
            }
        if _CASUAL_ONLY.match(text):
            return {
                "mode": "chat",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "casual",
            }

        # Informational Q&A — never force a troubleshooting interview
        if _INFO_QUESTION.search(text) and not _EXPLICIT_ACTION.search(text):
            return {
                "mode": "act",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "info_question",
            }

        # Already mid-diagnosis with tools run → keep moving, don't re-interview
        if completed:
            return {
                "mode": "act",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "prior_diagnostics_done",
            }

        if _EXPLICIT_ACTION.search(text) and category != "generic":
            return {
                "mode": "act",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "explicit_action_request",
            }

        # Vague *computer help* with no subsystem → one question
        if _VAGUE_ONLY.match(text):
            return {
                "mode": "ask",
                "max_questions": 1,
                "questions": [
                    "What’s going wrong in one sentence — what you tried, and what happens instead?"
                ],
                "category": category,
                "reason": "too_vague",
            }

        # Network without wifi/internet/phone context → one branch question, still can check
        if category == "network" and _NETWORK_BRANCH_NEEDED.search(text):
            if not _NETWORK_HAS_CONTEXT.search(text):
                return {
                    "mode": "ask_then_act",
                    "max_questions": 1,
                    "questions": [
                        "Is this Wi-Fi, Ethernet, or does the internet fail only in the browser?"
                    ],
                    "category": category,
                    "reason": "network_needs_branch",
                }

        # Printer problem with no detail → one question, still can check status
        if category == "printer" and _PRINTER_BRANCH_NEEDED.search(text):
            if not _PRINTER_HAS_CONTEXT.search(text):
                return {
                    "mode": "ask_then_act",
                    "max_questions": 1,
                    "questions": [
                        "Is the printer offline, stuck in the queue, or not showing up at all?"
                    ],
                    "category": category,
                    "reason": "printer_needs_branch",
                }

        # Frozen app without a name → ask which app, then still offer a check
        if category == "frozen_app" and not (extract_requested_app(text) or extract_app_name(text)):
            return {
                "mode": "ask_then_act",
                "max_questions": 1,
                "questions": ["Which app is frozen or not responding?"],
                "category": category,
                "reason": "frozen_app_needs_name",
            }

        if category == "launch_app" and not (extract_requested_app(text) or extract_app_name(text)):
            return {
                "mode": "ask_then_act",
                "max_questions": 1,
                "questions": ["Which app should I open?"],
                "category": category,
                "reason": "launch_needs_name",
            }

        if category == "new_window" and not (extract_requested_app(text) or extract_app_name(text)):
            return {
                "mode": "ask_then_act",
                "max_questions": 1,
                "questions": ["Which app should get a new window?"],
                "category": category,
                "reason": "window_needs_app",
            }

        if category == "close_app":
            action = parse_user_action(text)
            if action.get("kind") != "close_window" and not (extract_requested_app(text) or extract_app_name(text)):
                return {
                    "mode": "ask_then_act",
                    "max_questions": 1,
                    "questions": ["Which app should I close?"],
                    "category": category,
                    "reason": "close_needs_name",
                }

        if category == "run_command" and not extract_user_command(text):
            return {
                "mode": "ask",
                "max_questions": 1,
                "questions": ["What exact command should I run? You can paste it in backticks."],
                "category": category,
                "reason": "command_needs_text",
            }

        # Clear actionable categories → act (measure beats interview)
        if category in _ACT_FIRST_CATEGORIES:
            return {
                "mode": "act",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": f"clear_{category}_symptom",
            }

        # Network with enough context → act
        if category == "network" and _NETWORK_HAS_CONTEXT.search(text):
            return {
                "mode": "act",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "network_context_enough",
            }

        if category == "network":
            return {
                "mode": "ask_then_act",
                "max_questions": 1,
                "questions": [
                    "Does your phone get internet on the same Wi-Fi, or is everything offline?"
                ],
                "category": category,
                "reason": "network_partial",
            }

        # Generic / off-topic / everyday chat — let the model talk like a person
        if category == "generic":
            return {
                "mode": "chat",
                "max_questions": 0,
                "questions": [],
                "category": category,
                "reason": "conversation",
            }

        return {
            "mode": "act",
            "max_questions": 0,
            "questions": [],
            "category": category,
            "reason": "default_act",
        }

    @staticmethod
    def clarification_prompt_hint(assessment: Dict[str, Any]) -> str:
        """Short per-turn instruction injected into the system prompt."""
        mode = assessment.get("mode") or "act"
        if mode == "chat":
            return (
                "This is ordinary conversation, not a ticket. Reply like a person. "
                "Do not interview them, do not offer tools, and do not pivot to computer problems "
                "unless they bring one up."
            )
        if mode == "act":
            return (
                "Clarification policy: DO NOT interview the user. "
                "The issue is clear enough — request the best safe tool or give a short next step. "
                "Do not ask what tasks they usually do."
            )
        if mode == "ask_then_act":
            q = (assessment.get("questions") or [""])[0]
            return (
                "Clarification policy: Ask exactly ONE short question"
                + (f" (prefer: {q})" if q else "")
                + ", then offer a safe diagnostic tool. No multi-question lists."
            )
        q = (assessment.get("questions") or [""])[0]
        return (
            "Clarification policy: Ask exactly ONE focused question to identify the issue"
            + (f": {q}" if q else ".")
            + " Do not run tools until the symptom is clearer. No multi-question interviews."
        )

    @staticmethod
    def format_clarification_ask(assessment: Dict[str, Any]) -> str:
        questions = assessment.get("questions") or []
        if not questions:
            return "What exactly is going wrong on your computer?"
        if len(questions) == 1:
            return questions[0]
        return "\n".join(f"{i}. {q}" for i, q in enumerate(questions[:2], 1))

    @staticmethod
    def strip_interview_fluff(model_text: str) -> str:
        """Remove questionnaire-style model text when we should act, not quiz."""
        text = (model_text or "").strip()
        if not text:
            return ""
        # Drop obvious interview openings / numbered question dumps
        if _INTERVIEW_LEAD.search(text) or text.lower().count("?") >= 2:
            # Keep a short non-question lead-in if present before the quiz
            parts = re.split(r"(?=\n\s*\d+[\.\)])", text, maxsplit=1)
            head = parts[0].strip()
            # If head is still mostly questions / "I'll ask", drop it
            if (
                head.lower().count("?") >= 1
                or re.search(r"\b(ask|questions?|to start)\b", head, re.I)
                or len(head) > 280
            ):
                return ""
            return FixLoop.sanitize_model_text(head)
        # Strip trailing numbered question lists
        cleaned = _NUMBERED_QUESTION_BLOCK.sub("", text).strip()
        if cleaned.lower().count("?") >= 2:
            return ""
        return FixLoop.sanitize_model_text(cleaned)

    @staticmethod
    def sanitize_model_text(text: str) -> str:
        """Remove leaked tool JSON blobs from small-model replies."""
        cleaned = _RAW_TOOL_JSON.sub("", text or "").strip()
        # Also drop lone braces lines left behind
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        return cleaned

    @staticmethod
    def recommend_tools(
        message: str,
        *,
        os_type: str = "darwin",
        active_issue: Optional[str] = None,
        max_tools: int = 2,
        completed: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        category = FixLoop.classify_issue(message, active_issue)
        completed_set = set(completed or [])
        names = filter_auto_tools(
            ISSUE_TOOL_MAP.get(category, ISSUE_TOOL_MAP["generic"])
        )

        # Merge KB-inspired starters for oddball issues that still classify generic
        if category == "generic":
            matches = KnowledgeBase.find_similar_issues(message or active_issue or "")
            if matches:
                mapped = FixLoop.classify_issue(matches[0].get("issue", ""))
                if mapped != "generic":
                    category = mapped
                    names = filter_auto_tools(ISSUE_TOOL_MAP.get(mapped, names))

        app_name = extract_requested_app(message or "") or extract_app_name(f"{message or ''} {active_issue or ''}")
        action = parse_user_action(message or "") or {}
        if not action.get("kind"):
            action = parse_user_action(active_issue or "") or {}
        if "restart_application" in names and not (app_name or action.get("app_name")):
            names = [n for n in names if n != "restart_application"]
        if "open_application" in names and not (app_name or action.get("app_name")):
            names = [n for n in names if n != "open_application"]
        if "close_application" in names and action.get("kind") != "close_window" and not (
            app_name or action.get("app_name")
        ):
            names = [n for n in names if n != "close_application"]
        if "run_user_command" in names and not (action.get("command") or extract_user_command(message or "")):
            names = [n for n in names if n != "run_user_command"]

        out = []
        for name in names:
            if name in completed_set or is_diy_only_tool(name):
                continue
            arguments: Dict[str, Any] = {}
            reason = TOOL_REASONS.get(
                name, f"Run {name.replace('_', ' ')} to gather useful information."
            )
            if name == "restart_application" and (app_name or action.get("app_name")):
                target = action.get("app_name") or app_name
                arguments = {"app_name": target}
                reason = (
                    f"Restarting {target} is a light, reversible Stage-1 fix "
                    "when that app is frozen."
                )
            if name == "open_application" and (app_name or action.get("app_name")):
                target = action.get("app_name") or app_name
                arguments = {
                    "app_name": target,
                    "new_window": action.get("kind") == "new_window",
                }
                reason = (
                    f"I can open a new {target} window."
                    if action.get("kind") == "new_window"
                    else f"I can open {target} for you."
                )
            if name == "close_application":
                target = action.get("app_name") or app_name
                scope = "window" if action.get("kind") == "close_window" else "app"
                arguments = {"scope": scope}
                if target:
                    arguments["app_name"] = target
                reason = (
                    f"I can close a {target} window."
                    if scope == "window" and target
                    else f"I can close {target}."
                    if target
                    else "I can close the front window."
                )
            if name == "open_browser_tab":
                if action.get("url"):
                    arguments["url"] = action["url"]
                if action.get("app_name"):
                    arguments["browser"] = action["app_name"]
                label = arguments.get("url") or "a new tab"
                reason = f"I can open {label} in your browser."
            if name == "run_user_command":
                cmd = action.get("command") or extract_user_command(message or "")
                arguments = {"command": cmd}
                reason = f"I can run `{cmd}` — diagnostic only, after you approve."
            out.append(
                {
                    "name": name,
                    "reason": reason,
                    "read_only": name not in LIGHT_MUTATING_TOOLS,
                    "category": category,
                    "arguments": arguments,
                }
            )
            if len(out) >= max_tools:
                break
        return out

    @staticmethod
    def build_tool_offer(recommendations: List[Dict[str, Any]]) -> str:
        if not recommendations:
            return ""
        first = recommendations[0]
        names = [r["name"].replace("_", " ") for r in recommendations]
        joined = ", ".join(names)
        mutating = any(not r.get("read_only", True) for r in recommendations)
        reason = first.get("reason") or ""
        category = first.get("category") or ""
        category_lead = {
            "audio": "Sound issues are usually output device, mute, or an app holding the audio device.",
            "bluetooth": "Bluetooth glitches often clear after a quick radio reset and re-pair.",
            "display": "Display problems are often cable/port, projection mode, or GPU/memory pressure.",
            "battery": "Charging/drain issues need a quick look at power state and heavy apps.",
            "browser": "When only the browser misbehaves, memory and a light app restart are the usual next steps.",
            "frozen_app": "When one app is frozen, a light restart of that app is safer than touching the rest of the system.",
            "launch_app": "I can open the app you named — everyday apps only, after you approve.",
            "new_window": "A new window is different from bringing the existing app forward.",
            "open_tab": "I can open a new tab or the page you asked for.",
            "close_app": "I can close the app or window you named — everyday apps only.",
            "run_command": "Power users can ask me to run a diagnostic command they typed. I will not invent one.",
            "peripheral": "For USB and accessories, Pingpal stays at Stage 1: identify the device, then DIY if a replug does not help.",
            "printer": "Stuck print jobs often clear after checking the queue — Pingpal will not reinstall drivers in Stage 1.",
            "crash": "Crashes often leave clues in memory pressure, disk space, or a heavy process.",
            "camera": "Camera failures are usually permission, another app holding the device, or a cover/shutter.",
            "update": "Failed updates often need free disk space and a clean retry after reboot.",
            "login": "I can’t reset passwords, but I can help you pick the safest next recovery step.",
        }.get(category, "")
        if mutating:
            ask = (
                f"I can run **{joined}** next. This may change something on your computer. "
                "Should I go ahead?"
            )
        else:
            ask = (
                f"I can run **{joined}** — this only reads information and will not change settings. "
                "Would you like me to run it?"
            )
        chunks = [c for c in (category_lead, reason, ask) if c]
        # Avoid duplicating nearly-identical reason + lead
        deduped = []
        for c in chunks:
            if deduped and c.lower()[:40] == deduped[-1].lower()[:40]:
                continue
            deduped.append(c)
        return "\n\n".join(deduped)

    @staticmethod
    def format_diy(
        message: str,
        os_type: str,
        *,
        reason: str = "no_tool",
        active_issue: Optional[str] = None,
        pending_tools: Optional[List[str]] = None,
        include_howto: bool = True,
    ) -> str:
        category = FixLoop.classify_issue(message or active_issue or "", active_issue)
        guide = DIY_GUIDES.get(category, DIY_GUIDES["generic"])
        os_l = (os_type or "").lower()
        if "mac" in os_l or "darwin" in os_l:
            os_label = "Mac"
        elif "win" in os_l:
            os_label = "Windows"
        else:
            os_label = "Linux"

        if reason == "rejected":
            intro = (
                "No problem — I will not run that on your computer.\n\n"
                f"Here are detailed DIY steps for **{guide['title']}** on {os_label}:"
            )
        elif reason == "unsafe":
            intro = (
                "That action is not on Pingpal's safe allowlist, so I will not run it.\n\n"
                f"You can still fix **{guide['title']}** manually with these steps:"
            )
        elif reason == "unavailable":
            intro = (
                "I could not run an automatic check right now.\n\n"
                f"Use these DIY steps for **{guide['title']}**:"
            )
        elif reason == "unverified":
            intro = (
                "I tried that, but I could not confirm a visible result — "
                "so I will not pretend it worked.\n\n"
                f"Do this yourself for **{guide['title']}** on {os_label}:"
            )
        else:
            intro = (
                "I do not have a safe automatic tool for this exact step yet.\n\n"
                f"Here is a clear DIY path for **{guide['title']}** on {os_label}:"
            )

        lines = [intro, ""]
        matches = KnowledgeBase.find_similar_issues(message or active_issue or "")
        if matches and matches[0].get("simple_explanation"):
            lines = [intro, "", f"_{matches[0]['simple_explanation']}_", ""]

        for i, step in enumerate(guide.get("steps") or [], 1):
            lines.append(f"{i}. {step}")

        quick = guide.get("quick_tools") or []
        if quick:
            lines.append("")
            lines.append(
                "You can also use Pingpal Quick Tools without waiting on AI: **"
                + "**, **".join(quick)
                + "**."
            )

        if pending_tools:
            pretty = ", ".join(t.replace("_", " ") for t in pending_tools)
            lines.append("")
            lines.append(
                f"(You declined: {pretty}. Say what you want to try next if these steps do not help.)"
            )
        else:
            lines.append("")
            lines.append("Tell me what happens after you try these, and we will narrow it down.")

        if include_howto:
            try:
                from modules.howto_search import format_howto_section

                query = message or active_issue or guide.get("title") or "computer problem"
                lines.append(format_howto_section(query, os_type))
            except Exception:
                pass

        return "\n".join(lines)

    @staticmethod
    def recommendations_to_pending(recommendations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        pending = []
        for rec in recommendations:
            name = rec["name"]
            pending.append(
                {
                    "call_id": f"fixloop_{name}",
                    "name": name,
                    "arguments": rec.get("arguments") or {},
                    "read_only": bool(rec.get("read_only", True)),
                    "approval_required": not bool(rec.get("read_only", True)),
                    "reason": rec.get("reason") or "",
                }
            )
        return pending

    @staticmethod
    def verify_results(tool_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        notes: List[str] = []
        next_tools: List[str] = []
        issue_resolved_hint = False

        for item in tool_results:
            name = item.get("name") or (item.get("result") or {}).get("operation")
            result = item.get("result") or item.get("data") or {}
            if not result.get("success", True) and result.get("error"):
                notes.append(f"{name}: the check did not complete ({result.get('error')}).")
                continue

            if name == "check_disk_space" or (
                "percent_used" in result and result.get("mount_point") is not None
            ):
                pct = result.get("percent_used")
                volumes = result.get("volumes") or []
                worst_pct = pct
                worst_mount = result.get("mount_point") or "/"
                for vol in volumes:
                    if not isinstance(vol, dict):
                        continue
                    vp = vol.get("percent_used")
                    if vp is not None and (worst_pct is None or vp > worst_pct):
                        worst_pct = vp
                        worst_mount = vol.get("mount_point") or worst_mount
                for warning in result.get("warnings") or []:
                    if warning and str(warning) not in notes:
                        notes.append(str(warning))
                if worst_pct is not None:
                    if worst_pct >= 90:
                        notes.append(
                            f"Disk volume {worst_mount} is {worst_pct}% full — "
                            "low free space can cause slowdowns."
                        )
                        next_tools.append("clear_user_temp_files")
                    elif worst_pct >= 80:
                        notes.append(
                            f"Disk volume {worst_mount} is {worst_pct}% used — "
                            "worth freeing some space soon."
                        )
                    elif pct is not None:
                        notes.append(f"Main disk usage looks okay at about {pct}% used.")

            if name == "check_memory_usage":
                pct = result.get("percent_used")
                if pct is not None:
                    if pct >= 90:
                        notes.append(f"Memory is very high ({pct}% used). Closing apps may help.")
                        next_tools.append("list_high_resource_processes")
                    else:
                        notes.append(f"Memory usage is about {pct}%.")

            if name == "check_cpu_usage":
                pct = result.get("percent_used")
                if pct is not None:
                    if pct >= 85:
                        notes.append(f"CPU is under heavy load ({pct}%).")
                        next_tools.append("list_high_resource_processes")
                    else:
                        notes.append(f"CPU load is about {pct}%.")

            if name in ("test_internet_connectivity", "run_full_network_diagnostic"):
                dns = result.get("dns_working")
                http = result.get("internet_http_reachable")
                gw = result.get("gateway_reachable")
                details = result.get("details") or {}
                if isinstance(details, dict) and "internet" in details:
                    internet = details.get("internet") or {}
                    dns = internet.get("dns_working", dns)
                    http = internet.get("internet_http_reachable", http)
                    gw = internet.get("gateway_reachable", gw)
                if name == "run_full_network_diagnostic":
                    dns = result.get("dns_working", dns)
                    http = result.get("internet_http_reachable", http)
                    gw = result.get("gateway_reachable", gw)
                if dns is False:
                    notes.append("DNS lookup is failing — flushing DNS may help.")
                    next_tools.append("flush_dns_cache")
                if gw is False:
                    notes.append("The gateway/router did not respond — check Wi-Fi or the router.")
                if http is True and dns is not False:
                    notes.append("This computer can reach the internet.")
                    issue_resolved_hint = True
                if http is False and gw is True:
                    notes.append("Local network looks up, but internet/HTTP checks failed.")

            if name == "test_dns_resolution":
                if result.get("resolved"):
                    notes.append("DNS resolution succeeded.")
                else:
                    notes.append("DNS resolution failed.")
                    next_tools.append("flush_dns_cache")

            if name == "clear_user_temp_files":
                if result.get("success") and not result.get("partial"):
                    notes.append("Temp cleanup reported success.")
                    next_tools.append("check_disk_space")
                elif result.get("partial"):
                    notes.append("Temp cleanup was only partial — some files were skipped.")
                else:
                    notes.append("Temp cleanup did not fully succeed.")

            if name == "flush_dns_cache":
                if result.get("success"):
                    notes.append("DNS cache flush was attempted successfully.")
                    next_tools.append("test_dns_resolution")
                else:
                    notes.append("DNS flush may need admin rights or did not complete.")

            if name == "check_printer_status":
                printers = result.get("printers") or []
                if not printers:
                    notes.append("No printers were reported by the OS.")
                else:
                    notes.append(f"Found {len(printers)} printer status line(s).")
                    next_tools.append("clear_print_queue")

            if name == "check_print_queue":
                entries = result.get("queue_entries") or []
                if entries:
                    notes.append(f"There are {len(entries)} job(s) in the print queue.")
                    next_tools.append("clear_print_queue")
                else:
                    notes.append("The print queue looks empty.")

            if name == "clear_print_queue":
                if result.get("success"):
                    notes.append(result.get("message") or "Print queue clear was attempted.")
                else:
                    notes.append(result.get("error") or "Could not clear the print queue.")

            if name == "restart_application":
                if result.get("success"):
                    notes.append(result.get("message") or f"Restarted {result.get('app_name')}.")
                    if result.get("relaunched"):
                        issue_resolved_hint = True
                else:
                    notes.append(
                        result.get("error")
                        or "Could not restart that app — use the DIY steps and a how-to video next."
                    )

            if name == "open_application":
                if result.get("success"):
                    notes.append(result.get("message") or f"Opened {result.get('app_name')}.")
                    issue_resolved_hint = True
                else:
                    notes.append(result.get("error") or "Could not open that app.")

            if name == "close_application":
                if result.get("success"):
                    notes.append(result.get("message") or f"Closed {result.get('app_name')}.")
                    issue_resolved_hint = True
                else:
                    notes.append(result.get("error") or "Could not close that app.")

            if name == "open_browser_tab":
                if result.get("success"):
                    notes.append(result.get("message") or f"Opened {result.get('url')}.")
                    issue_resolved_hint = True
                else:
                    notes.append(result.get("error") or "Could not open that tab.")

            if name in ("draft_email", "draft_teams_message"):
                if result.get("success"):
                    notes.append("Draft opened for you to review. Nothing was sent, and I can't confirm it appeared on your screen.")
                else:
                    notes.append(result.get("error") or "Could not open the draft.")

            if name == "set_reminder":
                if result.get("success"):
                    notes.append(f"Reminder saved and read back: {result.get('due_local')}.")
                else:
                    notes.append(result.get("error") or "The reminder was not saved.")

            if name in ("print_file", "print_text"):
                if result.get("success"):
                    notes.append(result.get("message") or "The print request was accepted. Please check the printer.")
                    next_tools.append("check_print_queue")
                else:
                    notes.append(result.get("error") or "The print request failed.")

            if name == "open_file":
                notes.append(result.get("message") if result.get("success") else (result.get("error") or "I couldn't open that file."))

            if name in ("save_routine", "set_focus"):
                notes.append(result.get("message") if result.get("success") else (result.get("error") or "That didn't work."))

            if name == "save_note":
                notes.append(result.get("message") if result.get("success") else (result.get("error") or "The note was not saved."))

            if name == "print_test_page":
                if result.get("success"):
                    notes.append("Print request accepted by the system. Please confirm a page actually came out of the printer.")
                    next_tools.append("check_print_queue")
                else:
                    notes.append(result.get("error") or "The test page could not be sent.")

            if name == "run_user_command":
                if result.get("success"):
                    notes.append(result.get("message") or "Command finished.")
                    issue_resolved_hint = True
                else:
                    notes.append(result.get("error") or "Command did not run.")

        seen = set()
        unique_next = []
        for t in next_tools:
            if t not in seen:
                seen.add(t)
                unique_next.append(t)
        unique_next = filter_auto_tools(unique_next)

        return {
            "notes": notes,
            "next_tools": unique_next,
            "issue_resolved_hint": issue_resolved_hint,
        }

    @staticmethod
    def append_verification(explanation: str, verification: Dict[str, Any]) -> str:
        notes = verification.get("notes") or []
        if not notes:
            return explanation
        block = ["", "**Verification**"]
        for note in notes:
            block.append(f"- {note}")
        next_tools = verification.get("next_tools") or []
        if next_tools:
            pretty = ", ".join(t.replace("_", " ") for t in next_tools[:3])
            block.append(
                f"- Suggested next safe check/fix: {pretty} (I can run it if you approve)."
            )
        return (explanation or "").rstrip() + "\n" + "\n".join(block)
